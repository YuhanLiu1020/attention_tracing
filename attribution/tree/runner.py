"""V4 model execution: isolate only invalid decisions, never service failures."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import copy
import getpass
import json
import os
import sys

from .. import infer, second
from ..prepare import load, write_json

INVALID = {'JSONDecodeError', 'ValueError', 'KeyError', 'TypeError', 'IndexError'}
REPAIR = '只输出有效 JSON。检查字段类型、枚举、数量与编号，不增删输入编号。技术词只用 2 至 4 个英文单词。'


class Runner:
    def __init__(self, args):
        self.args = args
        self.budget = infer.Budget(args.budget)
        self.key = None

    def _execute(self, tasks):
        if not self.args.online:
            raise SystemExit(f'缺少 {len(tasks)} 个 {tasks[0][0].parent.name} 缓存。联网需要 --online。')
        if not self.key:
            self.key = os.environ.get('DEEPSEEK_API_KEY')
            if not self.key and sys.stdin.isatty():
                self.key = getpass.getpass('DeepSeek key (hidden): ')
            if not self.key:
                raise SystemExit('请设置 DEEPSEEK_API_KEY。')
        with ThreadPoolExecutor(max_workers=self.args.workers) as pool:
            statuses = list(pool.map(lambda t: second.execute(t, self.key.strip(), self.budget), tasks))
        print(tasks[0][0].parent.name, dict(Counter(statuses)),
              f'累计估算 USD {self.budget.spent:.5f}', flush=True)
        fatal = set(statuses) - INVALID - {'ok', 'cached'}
        if fatal:
            raise SystemExit('服务、网络或预算异常，当前批次未提交：' + ', '.join(sorted(fatal)))
        return [task for task, code in zip(tasks, statuses, strict=True) if code in INVALID]

    def fill(self, tasks):
        """Return invalid task paths; a missing cache or transport failure must stop the batch."""
        unique = {t[0]: t for t in tasks}
        missing = [task for path, task in unique.items() if not path.exists()]
        if not missing:
            return set()
        invalid = self._execute(missing)
        if not invalid:
            return set()

        repairs = []
        for path, body, check in invalid:
            fixed = copy.deepcopy(body)
            prompt = REPAIR
            if path.parent.name == 'incoming-v4':
                prompt += json.dumps(second.SCHEMA, ensure_ascii=False)
            fixed['messages'][0]['content'] += '\n' + prompt
            retry_path = path.parent / 'format_retry' / (second.digest(fixed) + '.json')
            repairs.append((retry_path, fixed, check))
        pending = list({r[0]: r for r in repairs if not r[0].exists()}.values())
        if pending:
            self._execute(pending)
        failed = set()
        for (path, _, check), (retry_path, _, _) in zip(invalid, repairs, strict=True):
            if not retry_path.exists():
                failed.add(path)
                continue
            response = load(retry_path)
            check(response['decision'])
            write_json(path, dict(response, format_retry=retry_path.name))
        return failed

