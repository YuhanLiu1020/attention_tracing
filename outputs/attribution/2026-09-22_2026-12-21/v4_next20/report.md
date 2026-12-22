# V4 新 20 人归因测试

2026-09-22 至 2026-12-20（UTC），已采集的真实历史帖子，使用冻结的 V4 词表。时间与原 20 人相同，作者 ID 零重叠。测试副本仅向前调整增量日期下界，未伪造时间；没有测试线上定时或重抓。

## 抽样与结果

从 panel 中筛选允许采集、1 至 600 帖的其他成员，每层 4 人，优先开发组与验证组，同组按帖数降序。5 人开发、10 人验证、5 人留出测试。已使用的 5 名留出作者后续不宜充当未见作者。

604 条帖子合成 580 个单元，578 个完成提取，246 个单元含候选并做了作者证据复核。原始分组有 537 条未解析回复或引用关系，不等于 537 条归因失败。仅使用这批输入提供的上下文。

248 条技术判断中，冲突两条单独保留。246 条可入表证据来自 13 人的 148 条帖子，核查发帖作者、URL、发帖时间、原文连续子串与表面词。独立母概念 36 个，独立子术语 213 个。母概念按作者与对话合并为 199 条。无技术证据的账号不代表没有其他关注对象。没有独立人工标签，不报告准确率。

| 样本 | 技术证据 | 去重记录 | 母概念 | 至少两人关注 |
|---|---:|---:|---:|---:|
| 全部 | 246 | 199 | 36 | 19 |
| 去掉 @sethkarten | 74 | 53 | 22 | 10 |

@sethkarten 占 391/604 帖，172/246 条证据。共同关注按作者 ID 去重。不能以帖子总量推断群体趋势。

## 运行诊断

- 原版单次运行失败。只重试缺失缓存，2 个抽取单元多次格式失败，隔离在 failed.json。
- 归并请求出现 HTTP 400，独立副本显式要求输出 JSON 后通过。保留原校验器，失败组补充格式说明，最后一组按单条拆开重试。
- 同一帖子 Action-Native Training 同时归到 Training Data 和 Robot Learning，原发布器中止。冲突两条在 conflicts.json，均不计入测试结果。此次离线汇总不等于生产增量无人值守通过。
- 原 50 个 Active 词条参与本批。与原样本合并后仅模拟晋升为 53 个，新增 Chain-of-Thought Monitoring, Multi-Agent Systems, Test-Time Search。new20.sqlite 与看板的状态是仅按新 20 人自身统计的独立结果，不用于正式反馈。
- 调用估算上界约 $0.54345，包含失败重试的保守预留。

## 母概念

| 概念 | 作者 | 去重记录 | 证据 |
|---|---:|---:|---:|
| AI Safety | 5 | 16 | 21 |
| Reinforcement Learning | 4 | 9 | 14 |
| Inference Efficiency | 4 | 6 | 12 |
| Coding Agents | 4 | 4 | 6 |
| Agent Harnesses | 3 | 30 | 40 |
| Agent Evaluation | 3 | 20 | 23 |
| Training Data | 3 | 11 | 11 |
| Information Security | 3 | 9 | 12 |
| Compute Infrastructure | 3 | 5 | 6 |
| Model Alignment | 3 | 5 | 5 |
| Open Research | 2 | 7 | 7 |
| Agent Applications | 2 | 5 | 5 |
| AI Economics | 2 | 4 | 4 |
| Model Architectures | 2 | 4 | 4 |
| Capability Evaluation | 2 | 3 | 3 |
| ML Systems | 2 | 3 | 3 |
| Robot Learning | 2 | 3 | 3 |
| Machine Intelligence | 2 | 2 | 2 |
| Model Compression | 2 | 2 | 2 |
| Agent Orchestration | 1 | 16 | 23 |
| Context Engineering | 1 | 6 | 7 |
| Post-Training Methods | 1 | 5 | 6 |
| Reasoning Models | 1 | 4 | 5 |
| Formal Verification | 1 | 3 | 4 |
| Recursive Self-Improvement | 1 | 3 | 3 |
| Test-Time Compute | 1 | 3 | 3 |
| Theorem Proving | 1 | 2 | 2 |
| Bug Detection | 1 | 1 | 2 |
| Continual Learning | 1 | 1 | 1 |
| Generative Media | 1 | 1 | 1 |
| Learning Generalization | 1 | 1 | 1 |
| Research Economics | 1 | 1 | 1 |
| Robot Control | 1 | 1 | 1 |
| Scaling Laws | 1 | 1 | 1 |
| Software Engineering | 1 | 1 | 1 |
| Software Testing | 1 | 1 | 1 |

## 作者明细

| 账号 | 组别 | 方向 | 帖子 | 含技术证据帖子 | 证据 | 母概念 |
|---|---|---|---:|---:|---:|---:|
| @danielrjiang | development | agents | 3 | 2 | 5 | 1 |
| @sethkarten | validation | agents | 391 | 104 | 172 | 33 |
| @bansalg_ | validation | agents | 9 | 1 | 1 | 1 |
| @fakhourysm | test | agents | 3 | 1 | 3 | 1 |
| @Eric_Wallace_ | validation | evaluation | 15 | 9 | 22 | 6 |
| @ethanjperez | validation | evaluation | 14 | 3 | 3 | 2 |
| @JesseDodge | test | evaluation | 16 | 2 | 2 | 2 |
| @jay4w | test | evaluation | 2 | 0 | 0 | 0 |
| @tri_dao | development | infra | 8 | 7 | 11 | 7 |
| @aurickq | development | infra | 3 | 0 | 0 | 0 |
| @banghuaz | validation | infra | 45 | 2 | 2 | 2 |
| @baizhou_zh83925 | validation | infra | 18 | 5 | 9 | 2 |
| @KarlPertsch | development | physical | 3 | 2 | 2 | 2 |
| @SirrahChan | validation | physical | 6 | 0 | 0 | 0 |
| @koustuvsinha | validation | physical | 5 | 0 | 0 | 0 |
| @SurajNair_1 | test | physical | 4 | 0 | 0 | 0 |
| @ZexuanZhong | development | training | 2 | 0 | 0 | 0 |
| @polynoamial | validation | training | 42 | 8 | 11 | 8 |
| @Real_HDong | validation | training | 1 | 0 | 0 | 0 |
| @GuillaumeLample | test | training | 14 | 2 | 3 | 3 |

## 待复核

- [@sethkarten](https://x.com/sethkarten/status/2106070869269533141)：初次抽取未通过校验。
- [@JesseDodge](https://x.com/JesseDodge/status/2121275938247733758)：初次抽取未通过校验。
- [@SurajNair_1](https://x.com/SurajNair_1/status/2133257902416896031)：Action-Native Training → Training Data
- [@SurajNair_1](https://x.com/SurajNair_1/status/2133257902416896031)：Action-Native Training → Robot Learning
