> 此页记录 V3 的历史实现。当前入口、词表和增量操作请看 [V4 说明](V4.md)。

# V3 · 母概念、细粒度术语与原始证据

[母概念看板](../../outputs/attribution/2026-09-22_2026-12-21/v3/index.html) · [归并明细](../../outputs/attribution/2026-09-22_2026-12-21/v3/crosswalk.json) · [锚点导出](../../outputs/attribution/2026-09-22_2026-12-21/v3/anchors.json)

只处理 V2 已核验的 topic 和 problem。公司、产品、模型、数据集、项目等沿用 [V2](../V2.md)。不改变作者、动作及立场，不运行 Attention、趋势或告警模块。

## 离线复现

在 attention_tracing 项目根目录运行，Python 3.10+。默认窗口 2026-09-22 至 2026-12-21（UTC，右端不含）。

```sh
python3 -B -m attribution.tree
python3 -B -m attribution.tree.incoming --sample
python3 -B -m unittest discover -s tests -v
```

第一条使用现有窗口的 V2 SQLite、词向量和模型缓存，生成 V3 数据库、看板与 JSON。第二条重播四个开发单元的抽取前召回和初检，输出 incoming_sample.json。无缓存时明确报错。原始抽取和模型判断缓存保留在 data/attribution/<窗口>/v3。输出在 outputs/attribution/<窗口>/v3。

## 方法和默认口径

1. 新输入可先在原文上召回。incoming.py 只用作者本人正文查找七个锚点。候选清单进入独立的 ANCHORS 字段，原帖和证据仍分开。只约束 topic 和 problem 的 name，实体名称与证据保持原样。不合规的目标留在 invalid，禁止混进已验证结果。
2. 历史迁移读取 V2 的 291 个概念与 318 条精确匹配作者的判断。保留 13 个已确认种子。对 278 个候选，用原词及引文召回 7 个母概念或已确认术语，再带旧标签提示抽取 2–4 词英文术语。连字符词、数字和缩写按空格分词。265 个使用抽取缓存，13 个反复不符合格式的候选在 [terms.json](terms.json) 中做词典修正。旧名称仍可搜索。
3. [vector.py](vector.py) 对 macOS NaturalLanguage 的 300 维英文词向量进行逆文档频率加权，结合稀疏技术词特征与原分类。术语、作者引文和原分类通道的混合系数为 0.65、0.35、0.42，混合后再归一化。用平均连接余弦相似度聚类，阈值 0.12，每批上限 10。此参数控制比较范围，不能用簇号作技术分类。英文词向量对中文和新缩写的支持较弱，保留原词补充匹配。
4. 模型在每个簇中逐条选择 MERGE 或 NEST，不提供 RELATED。同义可复用母概念本身或已有细粒度术语。不同机制应保留下位词。首轮母概念来自 [parents.tsv](parents.tsv) 的 44 个备选，复核新增 Software Engineering，避免把手工编程挂到编程智能体下面。[review.json](review.json) 保留 72 条按旧标签配置的校准规则和理由，模型建议仍存放在 proposal。规则来自本批数据，跨领域同名术语要复核。
5. 同一母概念或术语按研究者 ID × 对话 ID 去重。晋升采用独立研究者数≥2 或不同对话数≥3，同一串中多次提及只贡献一次对话。保留原有 13 个种子。母概念是固定分类选项，active 表示本窗口达到门槛。细粒度词只有 active 才进入下次召回库。threshold_at 为按当前词表和线程完成时间回推的首次达标时间，不能当作线上实际晋升时间。

本轮有 17 次 MERGE、261 次 NEST。MERGE 含 11 条直接复用母概念名称的记录，另外 6 条并入共用细粒度术语。直接关注母概念也有一条同名术语以便逐条追溯。最后有 45 个母概念、285 个标准术语、228 条母概念去重记录。两层不可相加。此前 13 个锚点之外有 Open Source 和 Fluid Intelligence 达标。此结果采用开发样本及当前校准规则，未估计独立准确率。

## 复用同一流程

用先前窗口导出的锚点处理下一批。不要拿本期结束时的词表声称复原了早期线上行为。若只做原帖测试，使用 V2 准备阶段导出的 units.json 数组作为输入。--recall-only 只查词，--online 让 DeepSeek 处理缺少缓存的输入。单独的 incoming 输出是初检，不覆盖既有 V2 复核结果。

```sh
ANCHORS="$PWD/outputs/attribution/2026-09-22_2026-12-21/v3/anchors.json"
python3 -B -m attribution.tree.incoming --anchors "$ANCHORS" --sample --recall-only
```

下例在已有新窗口 V1 缓存的前提下使用。先在当前终端设置 ATTR_WINDOW 为新窗口目录名。ATTR_ANCHORS 使原有 second.recheck 在原始输入阶段启用召回，未设置时 V2 按原规则运行。所有步骤请使用同一份冻结词表。V2 原有的开发样本选择和评估限制仍存在，换窗口缺少 dev_labels.tsv 对应原帖时需先配置该窗口的开发用例。

```sh
export ATTR_ANCHORS="$ANCHORS"
python3 -B -m attribution.second
python3 -B -m attribution.adjudicate
python3 -B -m attribution.concepts
python3 -B -m attribution.publish
python3 -B -m attribution.tree --anchors "$ANCHORS" --vectors --online
unset ATTR_ANCHORS
```

新窗口生成词向量需要 macOS 英文词向量和 swiftc。已有 words.json.gz 的窗口可跨平台离线重建。--split 只拆分缺少完整响应的簇。模型取现有 DeepSeek 配置，凭证通过 DEEPSEEK_API_KEY 或隐藏输入提供。--budget 复用整个窗口的累计估算，避免同时写同一窗口。词库或校准冲突时构建会中止，修完后重跑。模型缓存按请求内容区分。

## 表与核查

数据库位于 data/attribution/<窗口>/v3/attribution.sqlite。

| 表或视图 | 记录内容 |
|---|---|
| parents、terms | 节点、独立人数、独立对话、晋升状态与时间 |
| crosswalk | 旧概念 ID、召回、初抽、簇、模型建议、最终操作与修订理由 |
| evidence、lineage | 原始判断、发帖时间、作者、原帖链接、逐字引文及所属两层 |
| parent_mapping、term_mapping | 两个独立口径，event_ids 可追溯到一条或多条判断 |

```sql
SELECT parent,term,original,handle,created_at,evidence_quote,url
FROM lineage WHERE parent='Theorem Proving' ORDER BY created_at;
```
