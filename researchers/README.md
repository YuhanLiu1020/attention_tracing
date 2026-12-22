# 研究者资料与长期观测名单

初始版本 2026-12-21。打开 index.html 查看本地快照。初始 344 个候选，342 个不同的 X 数值 ID，333 份非空 Bio。2 人未取得资料，另有 9 人简介为空，其中 2 个账号受保护。304 人从 Bio 整理了机构信息，机构包括实验室、学校、项目团队和公开兼任，不保证为劳动关系。首批 50 人和候补 28 人已经过逐条资料核对，未测发帖活跃度。其余 266 人保留在复核队列，不能视为已确认研究者。

## 从项目根目录运行

Python 3.10+，离线重建只用标准库。刷新需要 curl 和网络，无须 API Key。指令不会改动主项目 config 或 posts 数据库。

```sh
python3 researchers/registry.py --build
python3 researchers/registry.py --cohort panel --format handles
python3 researchers/registry.py --cohort panel --track physical
python3 researchers/registry.py --cohort reserve --track infra
python3 researchers/registry.py --query drfeifei
python3 researchers/registry.py --cohort panel --split test --format ids
python3 researchers/registry.py --cohort panel --format roster
python3 researchers/test_registry.py
```

刷新命令为 `python3 researchers/collect.py --build`。建议每周运行一次。TTL 默认 168 小时，失败的账号下次重试。可用 `--limit 10` 限制本次查询数，用 `--ttl-hours 0` 请求全量更新。仅拉取公开资料，HTTP 429 停止本轮，等待服务恢复后再运行。没有安装定时任务。同时只运行一个写入进程。每次刷新后检查 ready 人数与未通过原因。不同接口可能缓存旧简介，observed_at 是本地成功取得资料的 UTC 时间，attempted_at 是最近请求时间，服务端时间可用时保存在 provider_timestamp 中。均不代表作者修改简介时间。

- inputs/seeds.json 保存第一版合并的目录种子，保留原始来源和目录职位。来源包括 [Crawlora](https://crawlora.net/ai-researchers-index)、[Autoxy](https://autoxy.ai/x-lists/ai-researchers-builders)、[RAGShelf](https://ragshelf.com/people/)、[AI/TLDR](https://ai-tldr.dev/influencers/) 及学术主页。后续可追加种子。此模块不重新爬取整个目录。
- inputs/profiles.jsonl 是追加式资料日志，保留成功和失败记录。首批通过第三方公开 [FxTwitter](https://api.fxtwitter.com/2/openapi.json) 与 VxTwitter 取得，刷新默认只用 FxTwitter v2。原始 Bio 字符串保留，仅存选定公开字段。展示名、简介和链接均视为外部数据。资料接口的 404 无法证明账号注销。
- inputs/bio_affiliations.json 是按 Bio 逐条整理的机构记录，inputs/reviews.json 记录人工判断、来源和校验信息。用户 ID 必须用字符串读写。目录名字与 X 显示名分别保存。资料变化时不沿用未复核结论。
- candidates.json、candidates.sqlite 和 index.html 是同源可再生输出。review_queue.json 包含全部待核对及暂缓记录。候补可通过 `--cohort reserve` 导出。
- panel.json 是当前成员及依据，panel_handles.json 和 roster.json 只含通过最新检查的成员，后者和主程序 load_people 兼容。调用 `from researchers.registry import select` 后可用 `[r for r in select(cohort="panel") if r["collectable"]]`。普通查询和页面导出包含筛选命中的全部记录，采集器应使用 ready 视图或检查 collectable。旧的 A/B/C 参数映射到 panel/reserve/pool，仅保留调用兼容性。
- 以 user_id 对接日后采集的作者 ID，主项目 researcher_id 为 xid_ 加数值 ID。旧的 x_ 加账号名仅保留在历史备份中。主程序 load_people 只插入新行，不会更新或删除旧成员。按日期判断成员资格应使用 memberships，不能根据主库里有无这个人判定。版本号见 version.txt，构建时按内容保存 versions/<版本号>.json，便于回放时固定当时见到的成员信息。请保留 inputs 和 versions 目录。

## 资格与证据

先看 X Bio 自述的当前角色、团队、擅长领域和公开贡献。previously、ex、former 表示过往经历，incoming 表示将来，未据此认定现职。学校、前雇主和提及账号不能直接认作现职。若 Bio 未写机构，affiliation 可为空，目录值单独列为 listed_affiliation。资料自述和网页发生冲突时优先记录自述并保留其他出处。

纳入者应有可辨认的研究工作、研究工程或实质开源贡献，能用公开账号、姓名、个人主页或实验室记录交叉对应。单纯新闻传播、营销和机构号不进入正式名单。当前自动步骤包括下载、字段验证、关键词提示、变更检测与输出。具体机构和研究资格需人工复核，未以关键词强行批准。复核时先读完整 Bio，expertise_hints 只是关键词命中，可能来自旧职。expertise 是核准的多标签背景，track 是研究方向抽样层。x_bio 表示简介直接支持方向，secondary 表示从外部资料补充，mixed 同时采用两类证据。初始观测组分别为 42、6、2 人。研究背景不能当作帖子标签。

身份变化、简介或显示名变化、受保护、资料刷新失败会暂停下游采集，保留当期成员身份。出现 ID 冲突时先查明改名或账号转让，在保留原始记录前提下另行处理映射，不能自动沿用。目录和 X 自述均可能出错，外部重要结论应回看个人主页和原始资料。

## 增补和进出

下列是占位命令，替换参数后才运行。review 表示复核人确认信息，--source 可以传多次。复核结果只能进入候补，变更现有成员资料不会改变其原有入组层。换人前检查剩余候补和旧成员状态。

```sh
python3 researchers/manage.py add HANDLE --name "Full Name" --source "https://example.org/research"
python3 researchers/collect.py --build
python3 researchers/registry.py --query HANDLE
python3 researchers/manage.py review HANDLE --id NUMERIC_ID --track infra --affiliation "Bio 中明确的团队" --expertise 推理系统 分布式系统 --basis x_bio --source "https://example.org/work" --reason "具体研究工作或贡献"
python3 researchers/manage.py change --leave OLD --join NEW --reason "复核结论及证据"
```

- 观测组上限 50 人，五层各 10 人。agents 为智能体，training 为训练与推理能力，infra 为计算和推理系统，physical 为多模态与物理智能，evaluation 为评测、安全与方法。每人只占一个名额，跨方向研究者可有多个专长标签。此设计方便比较，样本偏向英文和工业界，不能据人数估算领域总体分布。
- 变更前核实退出原因，如本人确认账号迁移、转为机构号、长期受保护或研究身份核实有误。一次超时、短期沉默、某个话题热度都不自动换人。建议按月复核。允许只退或补空位，同层替换，空位保留。实际生效时间和理由追加至 inputs/changes.json，时间严格递增到秒。退出后不删历史。回归或新补入者标记 external，不能自动继承测试集身份。
- inputs/baseline.json 固定初始 50 人，以 20261221 为种子在预先审定的每层 10 人内打乱，分为 6 人开发、2 人验证、2 人留出测试。保留文件原样，名单进出只改日志。它只划分作者，不能作为模型迁移有效的证据。

## SQL 与后续验证

```sql
SELECT track, split, COUNT(*) FROM ready GROUP BY track, split;
SELECT status, COUNT(*) FROM candidates GROUP BY status;
SELECT handle, user_id, stratum FROM memberships
WHERE start_at <= :utc AND (end_at IS NULL OR :utc < end_at);
SELECT requested, observed_at, status, http_status FROM profile_observations
WHERE requested = 'drfeifei' ORDER BY observed_at;
```

历史时间使用带 +00:00 的 UTC ISO 8601 字符串，成员区间左闭右开。首版形成前的历史回放只能称为按当前名单回溯，不能声称当时已在追踪。后续接入帖子后，先在开发作者的早期窗口定规则，用验证作者调阈值。保留同作者未来时间窗和未见作者未来时间窗分别考察时间稳定性与作者泛化。对转推、同一线程和重复内容分组去重并防止跨集合泄漏。测试作者和测试窗口在规则冻结前不参与调参。评估须另做人工标签和误报漏报复核。若每人帖子数量少，报告有效样本数，不把小样本当成充分验证。
