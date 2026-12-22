# 研究者 X 候选库

2026-12-21 离线快照。打开 index.html 筛选账号，或直接读取 candidates.json、candidates.sqlite。pilot.json 是首批试采的完整记录，pilot_handles.json 是采集器可读的字符串数组。正式名单 config/researchers.json 独立维护。以下命令均从 attention_tracing 根目录执行，无需 API Key。

```sh
python3 researchers/registry.py --priority A --format handles
python3 researchers/registry.py --track agents --linked-only --limit 10
python3 researchers/registry.py --query vLLM
python3 researchers/registry.py --priority A --format roster > data/pilot_review.json
python3 researchers/registry.py --track infra --sqlite data/infra_candidates.sqlite
```

roster 输出与 main.py 的名单格式兼容，只供复核，不会自动启用。SQLite 导出要求目标文件不存在。程序内可以直接使用 `from researchers.registry import select`，再调用 `select(track="training", priority="A")`。方向值为 agents、training、infra 和 other。预览与 SQLite 是本次 JSON 的同版快照；修改源 JSON 后用新文件名导出数据库。

```sql
SELECT track, COUNT(*) AS n FROM pilot GROUP BY track;
SELECT c.handle, c.focus, s.url FROM candidates c JOIN candidate_sources s USING(id)
WHERE c.priority='A' AND c.track='agents';
```

## 名单和证据口径

- 从 [Crawlora 实验室索引](https://crawlora.net/ai-researchers-index) 的公开人员表提取公开 X 链接，筛选研究岗位和与模型、智能体、开源系统相关的技术人员，排除明显产品营销和机构账号。结合 [Autoxy](https://autoxy.ai/x-lists/ai-researchers-builders)、[RAGShelf](https://ragshelf.com/people/)、[AI/TLDR](https://ai-tldr.dev/influencers/) 及个人学术主页补充和比对。覆盖选定页面，未遍历整个索引。具体出处见每行 source_urls。
- handle 去掉 @ 后按大小写不敏感去重。id 是本地暂用标识，未查询 X 用户数值 ID。后续应在真实采集时绑定稳定 ID，防止改名和账号转让导致错配。
- homepage_link 表示列出的个人网页含指向同一账号的 X/Twitter 主页链接。github_link 表示个人 GitHub 资料页存在该链接。directory 表示仅有目录线索。链接匹配不证明当前可访问、归属没变或近期活跃。listed_affiliation 和 listed_role 均是目录所列，缺失时留空，不保证为现职。
- A 为优先试采，各方向各选 10 人，每人有个人主页链接并有具体技术线索。B 为其他有资料页链接、多来源或额外研究线索的账号。C 为单一目录候选。优先级不评价学术能力。track 是预筛标签，每人只放一个主方向，other 也包含领域交叉、待细分候选。focus 是研究线索，不代表近期推文关注度。
- 采样偏向英文公开资料及工业实验室。账号均为 candidate，未计算近 60 天活跃度。建议先对 A 组试采，核对身份、研究贡献、近期技术表达及有效数据覆盖，再确认正式名单。未采齐的日期不能按零关注处理。历史回放需披露按当前名单选样造成的偏差。
- 正式启用前核对 config/topics.json。原项目示例词典偏向视频理解与具身智能，需补充智能体、训练与推理、基础设施的主题边界，不能从该名单直接推断研究者关注主题。
