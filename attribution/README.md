# 从每日发帖到可核查的关注映射

命令见[根目录快速开始](../README.md)。`python3 -m attribution daily --online` 是正式入口。`__main__.py` 先解析任务、设定数据窗口，再加载有窗口状态的模块。旧版 prepare、iterate、tree 等命令不属于日更步骤。无需生成推文级的 V1 或 V2 中间库。

## 研究口径

每个证据事件回答：哪位作者、在哪条帖子中、以何种行为、讨论了什么对象？只把作者自己的实质性讨论、质疑、实验、采用或研发视为候选关注。关注不是支持，也不能仅凭转述推断亲自采用。行为与立场作为属性，不在归因层赋予趋势分值。

例如同一研究者在同一对话的两段文字都讨论 Speculative Decoding。两段引文各自保留，子术语只记一次，对应母概念 Inference Efficiency 也只记一次。如果另有术语 Token Efficiency，子术语记录变成两条，母概念仍是一条。产品、论文、模型、公司等实体保留在批次审计中，不和技术主题混算。

## 数据路径

| 步骤 | 方法与边界 | 代码 |
|---|---|---|
| 采集 | 根据数值 user_id 取已审核研究者与技术创始人，和当前可采集面板核对；翻页、持久化原始响应、核对发帖者、只保留本人原帖、回复及带评论引用 | [history](../collection/history.py)、[timeline](../collection/timeline.py) |
| 组装 | 以帖子 ID 去重，合并批内可确认的自回复串；少量纯寒暄剔除。引用与外部回复单列 CONTEXT，作者段落单列 AUTHOR_TEXT，不把外部原文当证据 | [prepare.make_units](prepare.py)、[increment.from_posts](tree/increment.py) |
| 召回 | 批开始时使用已发布的 Active 词表。用作者文字做检索，候选名称、父级、定义和排除范围随前 7 项进入抽取提示。先判断焦点，再决定是否复用；相邻技术不能直接替换 | [incoming](tree/incoming.py)、[registry](tree/registry.py) |
| 初判 | JSON 结构检查、类别与行为枚举检查。区分 Focus 与背景。topic / problem 要求 2 至 4 个英文词，实体专名保持原样 | [second](second.py)、[recheck.txt](recheck.txt)、[schema](schema.json) |
| 独立复核 | 第二次判断只看候选与作者段落，不看初判动作或他人上下文。逐字检查目标、连续引文和作者段落；强行为须有第一人称证据，不确定时降级或送审 | [adjudicate](adjudicate.py)、[refine](refine.py)、[build.checked](build.py) |
| 归并 | 仅对本批通过证据门槛的技术焦点聚类。用本地英文词向量、稀疏技术词和分类叶节点特征，平均连接余弦聚类，默认每组最多 10 项。聚类只分配提示上下文，不直接决定同义 | [vector](tree/vector.py)、[increment.link_batch](tree/increment.py) |
| 父级审校 | MERGE 要求完全同义，NEST 用于更细粒度的技术。新母概念需边界定义；有新提案时全局复核名称、定义、前五子词，不发送原始证据。只对高度重合且无法划界的节点合并，已发布 ID 保持稳定 | [consolidate](tree/consolidate.py)、[review](tree/review.py) |
| 发布 | 校验事件 ID、双层映射覆盖、外键与唯一键，构建 SQLite、JSON 和静态 HTML；整批结束后新词表才供下批使用 | [clean](tree/clean.py)、[publish](tree/publish.py) |

**名称与晋升。** [style.json](tree/style.json) 管理缩写和连字符。NFKC 归一化、大小写折叠、保留字母数字产生 canonical_key。父子检测另做单复数比较。同名项记为 is_self_anchor，计入 direct_mentions 和母概念证据，不算独立子术语。新母概念须满足「至少 2 人或 3 个独立对话」并且至少 3 个子术语、边界明确且有排除范围。子词也须满足频次条件且父级已生效。未晋升的父子节点不会进入下次召回。threshold_at 只标识达到频次的时点。

**启动和增量。** 原项目默认用 `2026-09-22_2026-12-21` 的冻结 V4 快照，保留原证据。新任务用 `starter/` 的 38 个已确认母概念和 12 个术语作为固定可召回锚点，即使新名单暂未提到某锚点，它也不会被抹掉。只在新任务自身统计作者与证据；看板显示本任务观察到的节点，所以活跃节点数不一定等于词表长度。发布每次从 base 加已提交增量重算全量去重统计，历史内容不再调用模型、不重新聚类。当前版本适合单机中小规模持续运行，重建成本会随证据增长。

## 时间与输入

采集窗口为 UTC 左闭右开。`created_at` 是发帖时间，`collected_at` 为采集时间；线程以最后一段发帖时间作为 available_at。新任务第一步抓一天，随后每次抓两天来覆盖迟到帖子，按天串行提交。`state.until` 记录下一未完成日，重复运行不会重新处理已提交的帖子。超过一天才出现的迟到帖要用 batch 补录。若同一批内出现同 ID 不同作者、时间或正文，停止核查。系统不会自动重写已处理的历史修订。

`batch` 输入是 [采集器](../collection/README.md) 导出的 posts.json 数组。必要字段：字符串 tweet_id、user_id、researcher_id（xid_ 加 user_id）、handle、UTC 秒级 created_at 与 collected_at（以 Z 结尾）、author_text、url、reply_to_id、quoted_id；后两者可为 null。名单外、早于起日或已提交的帖子不会作为新作者证据。手工批次不推进日更日期。上下文仅用本批可用的关联帖；跨批缺失父帖可能使对话被拆开，context_gaps 记录的是关系数，不是失败帖子数。

## 失败处理

- **缓存与费用**：[runner](tree/runner.py) 按阶段和请求内容去重；模型、提示或输入变化会改变缓存键。单次模型任务最多尝试 3 次。对结构不合格的结果补充 JSON 规范再试一轮，仍不合格的归并组拆成单条。--workers 默认 6，控制模型并发；采集并发最多 8。--budget 读取任务级 usage.jsonl 的估算累计额，实际金额以服务商为准。
- **局部隔离**：invalid_output 为持续不合格的单元或归并项，invalid_target 表示部分候选无效，其余可继续。冲突时已有归属不被覆盖；同一新词出现多个父级则相互冲突的提案全部隔离，标记 conflicting_parent。已隔离项不作为有效证据。对应帖子纳入已处理集合，重跑不会自动重试这些项。复核后如要重试，建议另建隔离任务导入原帖对照，不要直接改 state 或 SQLite。
- **整批停止**：名单许可变化、采集不完整、缺缓存且未允许联网、预算或鉴权失败、服务或网络异常、全局边界不合法时，返回非零，当前未完成日不向后推进。先检查该窗口的 coverage.csv、issues.json 和 usage.jsonl，排除原因后重跑同一命令；已成功的请求和已提交的天数保留。
- **提交与恢复**：每个窗口用非阻塞文件锁限制单写者。校验通过后写 pending.json，再逐文件替换数据库和导出，最后原子替换 state.json。不是跨文件数据库事务；中断期间不要读半发布的结果。保留 pending，执行 rebuild 或直接重跑即可离线恢复发布。不要同时运行老版本的发布命令。

## 结果与排查

任务名映射见 `data/attribution/profiles/<名称>.json`。原始项目的默认任务不需要该指针。下列 W 为任务窗口，B 为排序后的帖子 ID 确定的批号。

| 路径 | 用途 |
|---|---|
| `data/timelines/`、`outputs/history/` | 原始分页、覆盖率、采集导出与失败原因 |
| `data/attribution/W/v4/base/` | 固定起点、名单、边界和词向量，禁止用日更产物覆盖 |
| `data/attribution/W/v4/state.json` | 已处理 ID、增量归属、新父级、进度和最近摘要 |
| `data/attribution/W/v4/batches/B.json` | 本批 ID、归因审核记录与摘要，含未入技术树的实体 |
| `data/attribution/W/v4/review/B.json` | 有局部问题时生成；按单元、事件或提案定位，需人工复核 |
| `data/attribution/W/v4/attribution.sqlite` | lineage、parents、child_terms、direct_mentions、active_anchors 及两层 mapping |
| `outputs/attribution/W/v4/` | index.html 看板、parent_mapping.json、term_mapping.json、crosswalk.json、active_registry.json、boundaries.json 和 summary.json |

在对应数据库核对结果：

```sql
PRAGMA integrity_check;
PRAGMA foreign_key_check;
SELECT status, count(*) FROM parents GROUP BY status;
SELECT parent, count(DISTINCT researcher_id) AS authors, count(*) AS evidence
FROM lineage GROUP BY parent ORDER BY authors DESC;
SELECT parent_id, researcher_id, conversation_id, event_ids
FROM parent_mapping LIMIT 10;
```

**验收范围。** 测试覆盖重叠窗口、采集中断、发布恢复、作者引文、异常响应、父级冲突、晋升及重复执行。demo 不验证外部服务。历史独立 20 人测试中，604 帖生成 580 个单元，2 个单元失败，另有 2 条归属冲突，最终 246 条证据、199 条母概念去重记录。此为缓存回放参考，不是准确率；无技术证据不等于研究者没有关注，仍需独立人工标注。

**迁移。** 仅分发运行包时用主项目的 `python3 -m attribution.package`；只打包明确列出的运行模块、必要面板字段、词表、向量与测试，不复制工作目录。若要续跑原进度，需另行受控迁移 profiles、对应窗口的整个 data/attribution/W、采集库和分页缓存，然后 rebuild。不得公开历史内容、缓存或密钥。主项目的 V1、V2 和 tree 下旧说明仅保留用于历史复盘。

