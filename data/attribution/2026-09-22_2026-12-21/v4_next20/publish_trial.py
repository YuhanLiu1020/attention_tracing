from trial import *
import csv, json, re
s=load(report/'summary.json')
people=load(report/'authors.json')
rows=load(report/'crosswalk.json')
terms=load(report/'terms.json')
parents=load(report/'parents.json')
with (report/'authors.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.writer(f)
    w.writerow(['账号','方向','组别','帖子','含技术证据帖子','证据','母概念'])
    for r in people:w.writerow([r[k] for k in ('handle','stratum','split','posts','technical_posts','evidence','parents')])
template=(ROOT/'attribution/tree/dashboard_v4.html').read_text()
template=template.replace('研究者在关注什么','新 20 人归因测试').replace('研究者关注 · 母概念与证据','V4 · 新 20 人归因测试')
template=template.replace('<a href="../v2/index.html">打开 V2 原文复核页 ↗</a>','<a href="authors.csv">作者明细</a><a href="report.md">测试报告</a>')
template=template.replace('<nav>','''<p class="muted">独立回放 · 604 帖，148 帖有技术证据。排除发帖最多的作者后，多人关注的母概念从 19 个降至 10 个。</p>
<p class="why">未进入统计：<a href="failed.json">2 个抽取失败单元</a> · <a href="conflicts.json">同帖 2 个归属冲突</a>。资格按本批单独计算，正式词表未更新。</p><nav>''')
template=template.replace('["Active 母概念",s.accepted_parents+" / "+s.parents]','["有技术证据的作者","13 / 20"]').replace('["可召回词条",s.anchors]','["多人关注",19]')
template=template.replace('活跃母概念','本批达标').replace('候选母概念','本批候选').replace('Active 母概念','本批达标').replace('Candidate 母概念','本批候选').replace('新晋锚点','本批达标术语')
payload=dict(window=WINDOW,last='2026-12-20',stats=dict(**s,parent_records=s['records']),parents=parents,terms=terms,rows=rows)
doc=template.replace('DATA_HERE',json.dumps(payload,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c'))
assert 'DATA_HERE' not in doc and 'v2/index.html' not in doc
(report/'index.html').write_text(doc,encoding='utf8')
lines=['# V4 新 20 人归因测试','',
'2026-09-22 至 2026-12-20（UTC），已采集的真实历史帖子，使用冻结的 V4 词表。时间与原 20 人相同，作者 ID 零重叠。测试副本仅向前调整增量日期下界，未伪造时间；没有测试线上定时或重抓。','',
'## 抽样与结果','',
'从 panel 中筛选允许采集、1 至 600 帖的其他成员，每层 4 人，优先开发组与验证组，同组按帖数降序。5 人开发、10 人验证、5 人留出测试。已使用的 5 名留出作者后续不宜充当未见作者。','',
'604 条帖子合成 580 个单元，578 个完成提取，246 个单元含候选并做了作者证据复核。原始分组有 537 条未解析回复或引用关系，不等于 537 条归因失败。仅使用这批输入提供的上下文。','',
'248 条技术判断中，冲突两条单独保留。246 条可入表证据来自 13 人的 148 条帖子，核查发帖作者、URL、发帖时间、原文连续子串与表面词。独立母概念 36 个，独立子术语 213 个。母概念按作者与对话合并为 199 条。无技术证据的账号不代表没有其他关注对象。没有独立人工标签，不报告准确率。','',
'| 样本 | 技术证据 | 去重记录 | 母概念 | 至少两人关注 |','|---|---:|---:|---:|---:|','| 全部 | 246 | 199 | 36 | 19 |','| 去掉 @sethkarten | 74 | 53 | 22 | 10 |','',
'@sethkarten 占 391/604 帖，172/246 条证据。共同关注按作者 ID 去重。不能以帖子总量推断群体趋势。','',
'## 运行诊断','',
'- 原版单次运行失败。只重试缺失缓存，2 个抽取单元多次格式失败，隔离在 failed.json。',
'- 归并请求出现 HTTP 400，独立副本显式要求输出 JSON 后通过。保留原校验器，失败组补充格式说明，最后一组按单条拆开重试。',
'- 同一帖子 Action-Native Training 同时归到 Training Data 和 Robot Learning，原发布器中止。冲突两条在 conflicts.json，均不计入测试结果。此次离线汇总不等于生产增量无人值守通过。',
'- 原 50 个 Active 词条参与本批。与原样本合并后仅模拟晋升为 53 个，新增 '+', '.join(s['new_anchors'])+'。new20.sqlite 与看板的状态是仅按新 20 人自身统计的独立结果，不用于正式反馈。',
'- 调用估算上界约 $'+str(s['costs_upper_usd'])+'，包含失败重试的保守预留。','',
'## 母概念','', '| 概念 | 作者 | 去重记录 | 证据 |','|---|---:|---:|---:|']
for p in parents: lines.append('| {name} | {authors} | {records} | {evidence} |'.format(**p))
lines+=['','## 作者明细','','| 账号 | 组别 | 方向 | 帖子 | 含技术证据帖子 | 证据 | 母概念 |','|---|---|---|---:|---:|---:|---:|']
for p in people:lines.append('| @{handle} | {split} | {stratum} | {posts} | {technical_posts} | {evidence} | {parents} |'.format(**p))
lines+=['','## 待复核','']
for r in load(report/'failed.json'):lines.append('- [@{handle}]({url})：初次抽取未通过校验。'.format(**r))
for r in load(report/'conflicts.json'):lines.append('- [@{handle}]({url})：'.format(**r['events'][0])+r['standard']+' → '+r['parent'])
(report/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
print(len(people),len(rows),len(terms),len(parents))
