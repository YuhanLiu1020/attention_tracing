# Attention · 日指标、信号与时点回放

**[V4 单组看板](../outputs/attention/2026-09-22_2026-12-21/v4/index.html)** · **[两组对照看板](../outputs/attention/2026-09-22_2026-12-21/comparison/index.html)**。默认打开 V4。HTML 内嵌统计、当前窗证据和原帖链接，可离线查看。真实历史使用 published 模式，不是事后宣称当时能发出的告警。

## 先计算，再验证

```sh
python3 -m analysis.monitor
python3 -m analysis.monitor --compare-next
```

第一个命令只使用 V4。第二个命令检查两份名单按数值 ID 无交集，分别在全新的内存数据库计算 V4 和 V4-next，固定同一窗口 2026-09-22 至 2026-12-20 和同一份规则。V4 使用归因库，V4-next 使用独立的 new20.sqlite，二者均核对采集库原文，不合并作者或证据，不用后者重调门槛。输出位于 `outputs/attention/2026-09-22_2026-12-21/{v4,comparison}/`，含 index.html、每组日指标 CSV、提醒日志和当次配置。comparison.json 另列逐日重合、方向变化与提醒匹配。新日更或普通回放则在各自输出目录生成独立 index.html。

## 计算公式

对目标日 $D$，记当前窗 $C=[D-2,D]$，基线窗 $B=[D-16,D-3]$。对研究者 $i$、主题 $k$ 和对话 $c$，在两窗合计的 17 天内选一个满足截点的最高行为分证据 $e^*_{ikc}$。讨论和提问为 1，实验为 2，采用为 3，构建为 4。每个胜出事件仅进入其发帖日所属的窗口。

$$
w_{ik}(W)=\sum_{c:\,date(e^*_{ikc})\in W} score(e^*_{ikc}),\quad
s_{ik}(W)=\frac{w_{ik}(W)}{\sum_j w_{ij}(W)},\quad
A_k(W)=\frac{\sum_{i\in U_W}s_{ik}(W)}{|U_W|}
$$

$U_W$ 仅含当窗至少有一条技术证据的作者，未提该主题的活跃作者份额为 0。先做个人归一化，因此一人即使贡献几十条帖子，在全体份额中最多也只占 $1/|U_W|$。热力图均值在有活跃作者的日期上平均，主题缺席取零，完全无样本的日子不计。三日窗彼此重叠，不能当作相互独立的实验。

$$
b_k=|\{i:w_{ik}(C)>0\}|,\quad M_k=\frac{A_k(C)}{A_k(B)},\quad
\Delta_k=A_k(C)-A_k(B),\quad
R_k=\frac{\#\{e^*\text{ 属于当前主题和窗口且分数}\ge 2\}}{\#\{e^*\text{ 属于当前主题和窗口}\}}
$$

17 天未满、没有基线作者或 $A_k(B)=0$ 时不触发。不要把从零出现当成无限倍上涨。$R_k$ 以去重对话记录为分母，不是帖子数或人数。

## 两级 Gate

| 类型 | 同时满足的条件 | 用途 |
|---|---|---|
| 关注提醒 | 当前活跃人数 ≥ 4、主题广度 ≥ 2、动量 ≥ 2、份额净增 ≥ 0.05（5 个百分点） | 值得回到原文看，不要求强行为 |
| 强信号 | 主题广度 ≥ 3、动量 ≥ 2、强行为占比 ≥ 0.30 | 保留原来的行动证据门槛 |

两级独立计算，同日同主题优先强信号。各自冷却 5 天，只有相对上一次发出的动量再次翻倍才提前解除。被抑制日不重置冷却。关注提醒用[配置](../config/attention_watch.json)和[查询](../sql/attention_watch.sql)，强信号用[原配置](../config/attention_rule.json)。例如 11 月 13 日 AI Safety 从 3.70% 增至 25%，增加 21.30 个百分点，动量 6.75，2/8 人关注，触发提醒但人数不足以发强信号。11 月 14 日降至 6.43 倍，冷却抑制。11 月 5 日 Inference Efficiency 的 100% 来自仅 2 位活跃作者，只标记为小样本峰值。

**提醒出口**：每日计算将结果写入 watch_log.csv、当天简报和看板，命中当天还会打印终端提醒。已有的 `--push` 同时支持两级提醒，仅显式开启后推送最新完整 UTC 日，不外发历史研究信号。脚本不会自动常驻。若只需本地提醒，可定时执行 `python3 -m attribution daily --online --attention`。修改关注规则后相同窗口会重算提醒，评估时请保存 method.json，不得用测试组反向选择阈值。

## 如何执行 SQL

[advance](daily.py) 每日先算 [votes](../sql/attention_votes.sql)，再算 [edges](../sql/attention_edges.sql)，最后算 [metrics](../sql/attention_metrics.sql)。三条 SQL 分别做 ROW_NUMBER 按对话取第一、SUM OVER 按作者归一化、按母概念聚合。参数由 Python 绑定，按天推进才能继承前一日边及冷却。不要在已结算的库中手动重复 INSERT。以下示例可单独查询**已计算**的历史关注候选：

```sh
python3 replay_engine.py replay --start 2026-09-22 --end 2026-12-20 --mode published
sqlite3 -readonly data/attention_daily/2026-09-22_2026-12-21/replay_published_2026-09-22_2026-12-20_c9133368bd.sqlite
```

```sql
.headers on
.mode column
.parameter init
.parameter set :start "'2026-09-22'"
.parameter set :end "'2026-12-20'"
.parameter set :min_active 4
.parameter set :min_breadth 2
.parameter set :min_momentum 2
.parameter set :min_delta 0.05
.read sql/attention_watch.sql
```

这一步输出冷却前的 7 条候选。Python [evaluate](watch.py) 按主题读取上一次真实触发日期和动量，得到 5 条提醒、2 条抑制。也可在 Python 中调用 `evaluate(db, Watch.load(), start, end)`，连接需设置 `db.row_factory = sqlite3.Row`。

## 跨样本检验

两份名单各 20 人，有去重证据的分别为 16 和 13 人。V4 为 318 条技术证据、5 次提醒，V4-next 为 246 条、3 次提醒。跨组按相同母概念 ID 对齐，不比较作者 ID。

1. 排除前 16 日，两组的当前窗和基线窗都至少有 2 位活跃作者后，剩下 38 个可比日。每日重合度 $O_D=\sum_k\min(A^1_k(C),A^2_k(C))=1-\frac12\sum_k|A^1_k(C)-A^2_k(C)|$。两组均为零的主题不贡献相似度。同日平均 8.46%。把第二组分别平移 ±7、±14、±21 天，每个偏移仅对两端均有效的日期取平均，再对六个均值等权平均，得到 11.24%。这只是错日参照，不是显著性检验。
2. 两组同日同主题的净变化绝对值都 ≥ 5 个百分点时比较符号，96 个日期与主题组合中有 49 个同向。这里允许从零出现，因其只比较差值，不做除法。
3. 每次 V4 提醒在 V4-next 的同一主题前后两天内寻找至少一次提醒，命中 0/5。日期边缘、发帖稀疏和不同研究方向都影响复现。两组共用词表、并非完全独立，观察结果不支持直接外推为全网趋势；需要外部标签或更大名单验证。

计算只依赖已发布的 V4 技术归因及原文证据，不调用 LLM。Python 3.10+，SQLite 3.31+。日更、回放和模板简报使用标准库，只有参数扫描需要 Pandas。以下均在项目根目录运行。

## 入口

```sh
# 独立合成演示，无需账号、外网或历史数据
python3 replay_engine.py demo

# 生产：按 UTC 日先采集、归因，再计算；只有上游会调用模型
python3 -m attribution daily --online --attention

# 已有上游数据，单独计算或重试下游
python3 replay_engine.py daily

# 严格按当日可见性回放；开始与结束日均包含
python3 replay_engine.py replay --start 2026-09-22 --end 2026-12-20 --mode observed

# 只研究历史发帖结构；不是当时真正可发出的信号
python3 replay_engine.py replay --start 2026-09-22 --end 2026-12-20 --mode published

# 降低广度的对照实验，与日更库隔离
python3 replay_engine.py replay --start 2026-09-22 --end 2026-12-20 --mode published --rule config/attention_experiment.json
```

新安装先按[总入口](../README.md)初始化并生成自己的归因数据，回放日期须在本任务起日及以后。支持 `--profile 名称`。默认 20 人历史快照仅存在原项目，不随运行包分发。`daily` 计算至昨天 UTC，不能超过归因已提交的最后一天；`--end` 含当日，和采集层 `--until` 不同。batch 补录不推进日更游标，研究单独导入的数据请用 replay。

## 时间边界与证据

[接入层](daily.py)只读 V4 的 lineage、crosswalk 和核验材料。历史原文从采集库 tweets 按 ID 读取，新批次还在私有 state.json 留存核验所需的作者输入与判定时间；不向看板导出整帖。逐项核对研究者 ID、发帖时间、URL、连续引文、引文中的原词，保存偏移和正文摘要。校验失败、既有 ID 内容变化、发布未完成时中止。未收录的历史旧批次若没有核验材料，不虚构可见时间。

所有日期按 UTC，自然日 D 的截点为 D+1 零点之前。先限制 `post_date <= :target_date`，并要求整个作者线程已经可用，再做排序和聚合。禁止用最终词表的 Active 状态筛历史边，避免提前使用晋升信息。指标针对母概念（含 Candidate）；术语和原文用于解释。

- observed：额外要求 known_at 在截点前。取发帖线程可用、首次采集、抽取、归并和归因判定时间的最大值。冻结基线以保存的母概念审校时间作为判定时间，新批以批内证据核验时间为准。次日补采不会算回昨日，首次可见时若仍在窗口内才计入。严格日更有此延迟；旧快照缺失逐条发布日志，无法复原实际服务上线分钟。
- published：用冻结的归因结果回看原帖发布时间和线程完成时间，不限制事后采集、归因与词表建立日期。这只能说明“按现在的分类，当时发了什么”，不能声称曾经实时报警。严格模式也不能消除上游名单选择偏差或语义误判。

## SQL 口径

1. [去重](../sql/attention_votes.sql)：在 D−16 至 D 的可见记录中，按研究者、母概念、对话 ID 取最高 action_score，平分时选最早发帖，再按帖子和事件 ID 打破平局。一个跨窗对话只计一次，以胜出帖子所在窗口为准。分值为讨论和提问 1、实验 2、采用 3、构建 4。仅技术焦点，不含背景、拒绝项或纯提及。
2. [个人份额](../sql/attention_edges.sql)：当前窗 D−2…D，基线窗 D−16…D−3。每窗分别计算个人在主题的分值和 / 个人全部主题分值和。每人总份额为 1，发帖量不额外增加投票权。较昨日的当前窗，没有这条边记 new；边仍在且最高单次行为分提高记 upgrade。新增不代表一生首次关注。
3. [日指标](../sql/attention_metrics.sql)：breadth 是当前窗该主题的独立人数；mean_share 为该主题个人份额之和除以当前窗所有有技术证据的作者数，未关注该主题的活跃人算 0。基线同理。momentum = mean_share / baseline_share。strong_ratio = 最高分 ≥ 2 的去重记录数 / 该主题全部去重记录数，不是作者占比。窗口不足 17 天、基线没有活跃作者、该主题基线为零分别标记 warmup、no_authors、new_topic，不发报。零基线的倍数为空。
4. 默认同时满足广度 ≥ 3、动量 ≥ 2、强行为占比 ≥ 0.30。只看未四舍五入的指标。每个主题独立冷却：距离上一次实际发出不足 5 个自然日时，只有动量达到该次的 2 倍才可再发；第 5 天解除。受抑制的候选不会重置时钟。

## 结果、增量与推送

数据库在 `data/attention_daily/<窗口>/<运行名>.sqlite`，导出在 `outputs/attention/<窗口>/<运行名>/`。daily 使用固定库，回放与参数实验使用独立文件。按日事务提交，daily_runs 是完成标记；重试只计算缺失日期。每轮重新核对输入一致性，刷新汇总 CSV。回放即使截短展示区间，也先从任务起点预热，以保留真实的前日边和冷却状态。为防不同规则混入旧日更库，配置有变化时拒绝原地续写。

| 表或文件 | 作用 |
|---|---|
| [attributions](../sql/attention_daily_schema.sql) | 作者、对话、母概念、术语、行为分、时间、引文与来源。宽表是输入，不能直接当成某一历史截面的可见集合 |
| attention_votes_daily / attention_edges_daily | 胜出证据 ID，个人份额、分值、前日峰值及边变化 |
| attention_metrics_daily | 有任一窗口证据的主题日指标及 passes |
| signals_log / alerts | 前者保留 emitted、suppressed、上一次发报与证据；后者只返回已触发信号。emitted 表示规则通过，不等于外部已送达 |
| daily_runs / deliveries | 日结与成功投递记录。无证据的日期仍有日结记录 |
| summary.json、各表 CSV、briefs/YYYY-MM-DD.md | 统计摘要、可分析表格和确定性中文简报 |

默认仅写本地。通过任务环境安全注入 `ATTENTION_WEBHOOK_URL` 后，执行 `python3 replay_engine.py daily --push`，或给完整日更命令追加 `--push`。只发送最近完整 UTC 日且实际有信号的简报，不倒灌历史。HTTPS POST JSON 包含 id、target_date、markdown（含引文和链接），不跟随重定向。接收端按 Idempotency-Key 去重；成功的 2xx 响应才落投递记录。同日重跑跳过成功项；网络失败请同日重试。定时器需由部署者安装，勿在日志中打印密钥。

## 参数实验

```sh
python3 -m pip install -r requirements-attention.txt
python3 replay_engine.py sweep --start 2026-09-22 --end 2026-12-20 --mode published --grid config/attention_grid.json
```

一次用 SQL 计算逐日特征，Pandas 对[网格](../config/attention_grid.json)做笛卡尔积，每组独立重置冷却并按时间重放。查看 thresholds.csv 中的 passed、alerts、topics。可追加 `--labels labels.csv`，列为 target_date,topic_id,relevant（0 或 1）。需覆盖全部候选信号并标注漏报正例，禁止重复键。提供标签后计算 TP、FP、FN、Precision、Recall、F1；未标注时只给数量，不推断“最优”。先在校准期选阈值，再在后续保留期核验，最后把批准配置保存为独立 JSON 并用 --rule 指定。既有 daily 规则保持冻结。

原项目 90 天实测：318 条证据均在 2026-12-21 补采。9 月 22 日至 12 月 20 日 observed 不应出现可见记录；published 的三日最高广度仅 2，默认不发报。仅将广度降到 2 的试验中，11 月 13 日 AI Safety 达标，次日被冷却抑制。该案例说明规则能执行，不证明阈值优劣或语义正确。合成 demo 中 1 月 17 日首次发出、18 日抑制、19 日二次加速；示例不是真实研究者信号。

