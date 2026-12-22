# 从研究者帖子到趋势：160 人实验

项目总说明见根目录 `README.md`，趋势看板可离线打开根目录 `dashboard.html`。

从含 `replay_engine.py` 的项目目录运行。当前实验固定 UTC [2026-09-22, 2026-12-21)，90 个完整自然日。读 [A/B 看板](../outputs/scale160/index.html)、[覆盖明细](../outputs/scale160/coverage.json)、[互测及参数](../outputs/scale160/comparison.json)、[错误审计](../outputs/scale160/entity_check.json)。日更仍用 [原入口](../README.md)，不共享实验名单、模型账本或报警历史。

## 本次结果

**探索性重建，不能当作历史实盘或完整覆盖验收。** 名单固定 80+80，分页达到完成条件 156/160。A 组 ahatamiz1、danielhanchen、sh_reya 和 B 组 Teknium 分页超时，已取部分保留。两组各有 65 人实际发帖，分别有 44、50 位作者进入当前窗胜出票。共 7,380 帖（A 3,105、B 4,275），2,007 条归因证据（1,019、988），另有 121、76 个复核项，不能视为同数量的错帖。模型账本累计估算 5.74 美元。严格 observed 回放历史可见票数为零。

| 当前窗 | 可比日 | 同日重合 | 错日对照 | 净差 | 方向一致 | 关注 A→B | 关注 B→A |
|---|---:|---:|---:|---:|---:|---:|---:|
| 3 天 | 74 | 30.43% | 27.33% | +3.10 个百分点 | 121/198 | 16/61 | 16/72 |
| 7 天 | 70 | 42.89% | 40.31% | +2.57 个百分点 | 88/144 | 15/56 | 13/60 |
| 3 天，仅完整分页 77+79 | 74 | 28.64% | 25.09% | +3.55 个百分点 | 127/212 | 15/56 | 16/71 |

预热后 3 天窗平均活跃人数 A 7.80、B 9.45。7 天窗重合较高，但错日也上升，不能当作同步趋势预测能力变强。单次分组也不能隔离增大样本量的因果效果。建议后续在同一 160 人库内固定来源分层做多轮子抽样，用同日减错日的净差和区间判断收益。

**需要复核的强信号**：3 天窗 A 无、B 仅 2026-10-23 Training Data；7 天窗 B 在 10-27 触发。3 天窗 B 动量 16.30 倍，3 人、3 个对话、2 天，A 未复现。原帖分别谈[数据污染](https://x.com/klieret/status/2113291246475313526)、[训练环境](https://x.com/Eric_Wallace_/status/2113718905562862065)、[覆盖](https://x.com/sethkarten/status/2113374229999628337)。不能认定为同一事件，可能是母概念过宽；优先检查归因粒度和事件规则，不把跨组未命中直接当误报。

40 条固定实体开发标注：21 TP、14 TN、0 FP、5 FN，召回 80.77%，另 1 条命中但动作不同。漏掉的标注为 WildDet3D、Claude Code、Codex、ASPIRE、Siren。实体计分用规范名严格匹配，漏例仍需复核别名。独立的 61 个复核样本尚未人工标注，不能报告信号 precision/recall。

## 入口与恢复

```sh
python3 -m scale160
python3 -m scale160.validation
python3 -m unittest discover -s tests -p 'test_scale160.py'
```

第一条用已提交的 V4 事实重建 SQL 表、CSV、HTML 和复核样本；只需 Python 3.10+ 和支持窗口函数及生成列的 SQLite。第二条仅重算复核。实验无需 Pandas，原 [调参入口](../analysis/README.md) 的网格分析才需要对应依赖。

**全新隔离副本**需要保留 `researchers/candidates.json`、`attribution/starter`、`outputs/history/2026-09-22_2026-12-21` 的原 50 人采集快照，以及代码、配置、模板。无实验输出时，在有 curl、联网和适当授权的条件下运行：

```sh
python3 -m scale160 --online --budget 10 --workers 6
```

该命令冻结名单，调用 `collection.history` 补采 110 人，顺次运行两组 V4，最后调用 `analysis.daily`。联网调用官方 DeepSeek，密钥用环境变量 `DEEPSEEK_API_KEY` 或隐藏输入；计费按项目设定的输入/输出单价累计估计，不是账单承诺。两组共用 `data/scale160/usage.jsonl` 和任务锁，模型成功响应按请求摘要缓存。HTTP 429 或预算不足中止，待恢复后重试同命令。原始页先落盘再沿 bottom 游标前进，重复采集复核游标，失败不推进正式发布。`--workers` 控制模型并发，时间线采集单独限制。可选 `python3 -m scale160.attribute --warm --online` 预抽原 50 人；`--prefetch` 预抽已下载新帖。两者不发布。模型更新、无缓存重跑不能保证相同结果。

正常比较要求所有账号达到 crossed_start 或 timeline_end 且零数据冲突。接口失败可以在**独立的探索副本**运行 `python3 -m scale160.attribute --allow-partial --online` 再 `python3 -m scale160`，只使用已取到的真实页，显式标记覆盖不完整；它不能用来验收完整 80×2。已经冻结的副本拒绝增补，后续完善覆盖要从未发布的隔离副本重跑，保留旧结果。不要删除冻结清单来混用版本。

## 数据和表

- 目录来自 Crawlora、Autoxy、RAGShelf、AI/TLDR 和个人主页，简介是研究者库中 FxTwitter/VxTwitter 的 X 公开资料快照，详见[来源及审核规则](../researchers/README.md)。正式 50 + 候补 28 + 按公开角色、技术贡献和目录对应关系筛选的候选 82。后者是助手筛选，原状态仍为 needs_review，不等同人工确认。`selection.tsv` 锁定 ID、handle、简介摘要和抽样方向，`data/scale160/roster.json` 保存原始审核状态与来源；临时 backfill 适配器不写正式 panel。方向只是分层用，无法细分的列 research。按 (来源,方向) 分桶，桶内排序 SHA256("scale160-v1:"+researcher_id)，全局交替 A/B，每组 25+14+41，ID 与 handle 均不交叉。不是随机总体样本，不能按活跃度或结果换人。
- [采集](../collection/history.py)请求 FxTwitter v2 profile/statuses 公开时间线，含回复，仅保留数值作者 ID 一致的本人原帖、引用、回复，排除纯转发。帖子 ID 去重，正文或作者冲突阻断。连续两页全部本人帖早于起点或时间线结束视为接口分页完成，不保证找回删除、限流或平台隐藏的帖子。`data/timelines/*_scale160` 保存原页和进度；[schema.sql](../sql/schema.sql) 的 researchers、tweets 以稳定 ID 为主键，[history.sql](../sql/history.sql) 的 history_runs、history_posts、history_coverage 记录窗口、帖子关系和逐人状态。新增数据写 `data/scale160/source.sqlite`，历史 50 人从原 posts.json 读，不修改正式库。
- 每组 `data/attribution/2026-09-22_2026-09-22_scale160{A,B}/v4/` 下的 posts.json 才是实际输入；`attribution.sqlite` 由 [publish.create](../attribution/tree/publish.py) 和 [clean.database](../attribution/tree/clean.py) 建立。lineage 一行一条可引用事件，crosswalk 保留原词到标准词与父级的映射，parents/terms 记晋升与阻断，active_anchors 是后续召回词表。batches 存抽取判断和隔离原因，state.json 记录已见 ID、证据原文、可用时间和提交状态。`outputs/attribution/同名窗口/v4` 有边界、历史映射和分组看板。
- `data/scale160/{A,B}_{published_3d,published_7d,observed_3d}.sqlite` 分库计算。[DDL](../sql/attention_daily_schema.sql) 依次建立 attributions（事件）、attention_votes_daily（目标日与胜出事件）、attention_edges_daily（日×窗×人×主题）、attention_metrics_daily（日×主题）、signals_log（通过强门槛的发送或抑制记录）及 alerts 视图。daily_runs 存逐日计数，run_config 锁规则。实验附加 panel、provenance、evidence_quality 和 attention_audit 视图。观察提醒 watch 与强信号分开，见 `outputs/scale160/*_alerts.json`，其中 refs 对应 event_id；本实验不推送。

## 1. 动态技术归因

两个进程从相同的 50 个 V4 锚点与空映射开始；各组内原 50 来源和新增来源分别构建线程，跨来源父帖不会互补，缺上下文记 missing。按同作者回复链组成 unit，外部上下文只辅助消歧。仅凭作者文本用本地词向量、TF-IDF 稀疏特征和词面匹配召回 7 个锚点。模型提出术语、行为和逐字引文，第二轮独立判断，程序校验 surface 在引文中、引文在该作者原帖中；证据不足、非焦点、实体或纯提及不进入技术趋势。引文可核验不代表语义一定正确。

按 unit 最晚发帖时间和 ID 稳定排序。每 150 条技术判断做一次局部余弦平均链接聚类，向量组合术语、引文和分类叶节点（权重 0.65、0.35、0.42），相似度低于 0.12 停止，单簇最多 10 条。分块限制矩阵内存，不能保证跨块近义词全部相遇。模型根据定义与排除项选择 MERGE（同义复用）或 NEST（细分或提出新父级），新父级统一审边界。规范键只允许一个归属，已有父级优先，冲突隔离；保留 previous_parent、previous_standard、operation、cluster、事件 ID 和审核时间。直接提及母概念不算子概念。普通新词需要 ≥2 位作者或 ≥3 个对话，且母概念可用；新母概念还需 ≥3 个真实子概念且定义和排除项明确。起始锚点保留。计算读全体通过证据审核的技术焦点，不拿期末 active 状态倒筛历史。

## 2. Attention 与 SQL

目标日 D，w=3（对照为 7）。当前窗 [D-w+1,D]，基线 [D-w-13,D-w]。先按 `post_date <= :target_date` 及 available_at 过滤；讨论/提问 1、亲自实验 2、采用 3、构建 4，由 SQLite CASE 生成。跨两窗按 (作者 i,母概念 k,对话) 只留最高分，平分按发帖时间、帖子 ID、事件 ID 升序取首条。归入胜出帖所属窗。对话 ID 为可追溯的回复链根，不是全平台完整线程。

1. 窗 W 内个人得分 s(i,k)=Σ胜出分，个人份额 p(i,k)=s(i,k)/Σ_j s(i,j)。活跃集 I 为窗内有任意技术票者，其他人不入分母；活跃但未提 k 者该项按 0 计。
2. 广度 B=关注 k 的不同作者数，群体份额 P=Σ_i p(i,k)/|I|，动量 M=P当前/P基线，净增 Δ=P当前−P基线。强行为占比 R=分值≥2 的胜出票数/全部该主题胜出票数，不是按作者算。另报去重对话数、不同发帖日数。活跃少于 4、基线活跃少于 2、主题作者或对话少于 2 任一满足标低样本，不改原门槛。
3. [daily.advance](../analysis/daily.py) 在每日事务中绑定 target_date、begin、mode、current_days 和规则，按 [votes](../sql/attention_votes.sql) → [edges](../sql/attention_edges.sql) → [metrics](../sql/attention_metrics.sql) 执行。前 w+13 天预热；基线无人或主题基线为零均不以无穷大触发。和昨天当前窗比，边从无到有记 new，峰值上升记 upgrade。

```sh
sqlite3 -header -column data/scale160/A_published_3d.sqlite
```

```sql
SELECT target_date,topic,breadth,conversations,active_days,low_sample,
       round(mean_share,3) AS share,round(momentum,2) AS multiple,
       strong_ratio,independent_proxy,quality,passes
FROM attention_audit WHERE target_date='2026-12-20' AND breadth>0
ORDER BY share DESC;

SELECT s.target_date,s.topic,s.status,a.handle,a.evidence_quote,a.url
FROM signals_log s JOIN attention_votes_daily v USING(target_date)
JOIN attributions a ON a.event_id=v.event_id AND a.topic_id=s.topic_id
WHERE v.period='current' ORDER BY s.target_date,a.handle;
```

## 3. 信号与互测

- 强门槛 B≥3 且 M≥2 且 R≥30%；观察门槛活跃≥4、B≥2、M≥2、Δ≥5 个百分点。各自按主题从上一次实际发送冷却 5 天，期间仅动量再翻倍才发；同日强信号优先。抑制不是漏报。
- [quality.py](quality.py) 给每条当前票找引用 ID、回复父 ID、外链主机与路径，最后回退原帖 ID。不同人指向同一来源标为同源；去链接和提及、NFKC 规范化后相同正文、纯 RT 或不足 15 个非空白词字符不计独立评论。按时间贪心保留不同作者、来源和对话的票作独立来源人数代理。相同来源上 ≥2 人有不同实质评论且跨 ≥2 个发帖日为 event；不同来源 ≥2 人且跨日为 topic；其余为 shared 或 thin。共同来源不等于独立验证，不同链接也可能讲同一事件；链接参数、短评、改写、缺失父帖可能误分。质量标记供核查，不擅改原门槛。
- 两组过预热且当前、基线各 ≥2 位活跃才比较。日重合 O(D)=Σ_k min(P_A,P_B)，缺席为零，不奖励双零。错日对照为将 B 移 ±7/14/21 天，在各自有效交集取均值后六个方向等权平均。两侧净变化绝对值都 ≥5 个百分点才比较方向。按同一母概念 ID、相距 ≤2 天查对组实际发送，A→B 和 B→A 分别计命中/发送数，不是严格一一匹配，分母 0 表示不可评估。互测衡量复现，不是准确率；共享初始词表、机构集中、窗口自相关和组间异名均会影响它。

## 4. 时点与版本

若有账号采集中断，另产出 `published_3d_complete`。这组对照只在统计之前剔除中断账号，按剩余人员重新做对话去重、分母、触发和冷却，保留原归因与词表不变。它检验的是缺历史账号的票对结论的影响，不等同于重新抽样和重新训练。

`published` 是**事后重建**：发帖日及整个 unit 最晚发帖时间须在 D 结束前，但名单、词表、批量分类可能含后验知识。`observed` 还要求 known_at（采集、上下文、抽取、归因、提交等时间的最大值）在 D 结束前；本次先结束历史窗口再采集，因此不应得到历史可见报警。不能把当前词表回填的曲线说成当时已知。

`data/scale160/freeze.json` 保存名单、来源、批次、规则、SQL、初始词表与最终映射摘要，provenance 记录清单摘要。重放发生版本漂移则报错；这只保证同一冻结实验可重算，不证明当时已有这套词表。真实历史模拟必须从首次在线归档起保存当日有效名单、词表、规则和提交时间，在变更日切版本，禁止逆向覆盖已结算日。离线重算不重新推理。

## 5. 误报漏报

[固定 40 条开发标注](../attribution/dev_labels.tsv) 是实体焦点和行为样本。按 tweet_id、kind 和规范化实体名（含原文别名）匹配 eligible+focus 判断，“-”为负例。entity_check.json 报 TP/FP/FN/TN、正例动作不一致和逐条依据。它不是独立盲测，也不能给出主题或信号准确率。

[复核样本](../outputs/scale160/review_cases.json) 在每组强信号发送、未发送但 ≥2 人、单人、无主题原帖四层按 ID 摘要各取至多 10 条，保留原文链接。先盲看同主题同日窗口与上下文，核对是否确有持续讨论且值得发强提醒；无主题原帖只评估是否漏技术焦点，不混入信号得分。在 `data/scale160/review.json` 对应 ID 填布尔 truth、reviewer、reason，错例按最早失败阶段填 stage：collection（独立源证实遗漏）、extraction（原文在但焦点或动作错）、attribution（词表错挂/错并）、trigger（证据正确但门槛/冷却错）。留空 null 不计分，执行 `python3 -m scale160.validation`。precision=TP/(TP+FP)，recall=TP/(TP+FN)，零分母返回 null。样本分层未按总体权重校正，不能据此推断全网误报率；完全没抓到的帖子还需外部对照，不能只靠本库识别。

