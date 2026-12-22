# X 历史帖子采集

从采集直接更新归因与看板，请使用[统一入口](../README.md)：`python3 -m attribution daily --online`。以下命令只采集，不调用归因模型。

从项目根目录用 Python 3.10+ 和 curl 运行。无需 API Key、登录浏览器或调用语言模型。默认使用 [FxEmbed 公开时间线接口](https://docs.fxembed.com/api/twitter/operations/2profilehandlestatuses/) 及 researchers/panel.json 中可采集的观测者。服务由第三方提供，可能发生缓存、限流、漏帖或停服。采集脚本不会触发付费调用。

## 使用

```sh
# 默认回溯到昨天为止的 90 个 UTC 自然日
python3 -m collection.history

# 固定首轮区间。重复执行从本地分页缓存继续
python3 -m collection.history --days 90 --until 2026-12-21

# 仅使用已下载数据重新生成导出，完全不联网
python3 -m collection.history --days 90 --until 2026-12-21 --offline

# 日常更新示例，每天运行一次，向前覆盖两天
python3 -m collection.history --days 2

# 主动重新请求同一窗口，使用独立的缓存和输出目录
python3 -m collection.history --days 90 --until 2026-12-21 --batch refresh1

# 在临时数据库测试，不访问网络
python3 -m unittest discover -s tests -v
```

- `--until` 为不包含在结果中的 UTC 日期，默认今天。首轮 [2026-09-22 00:00 UTC, 2026-12-21 00:00 UTC) 共 90 天。和本地时差无关。日常更新若停跑超过两天，请扩大 --days，至少覆盖上次成功采集日。未安装定时任务。
- 每个窗口首次运行冻结名单版本及作者分组。运行中断后用原参数恢复。恢复联网时再次检查当前许可名单，已退出或暂停的成员不会继续请求。需更换成员、重查迟到数据或验证服务端修订时，指定新的 --batch。缓存目录保留历史原始输入，使用期间不要并发写同一窗口。
- 每个账号独立跟随返回的底部游标，含回复。默认并发 5、每人最多 200 页，可用 --workers 和 --max-pages 调整。失败最多尝试三次，404 时尝试按数值 ID 请求，遇到限流暂停。服务恢复后复用原命令续采。
- 退出码 0 表示没有中断或待复核错误，2 表示参数错误或部分结果需要处理。先查 coverage.csv、issues.json 和命令行日志。数据库默认 data/attention.sqlite，--db 可指定其他文件。重跑相同原始数据不重复写入帖子。每次导入会新增运行日志。

## 口径

以 created_at 即原帖发出时间为筛选、排序、每日计数、后续历史回放的主时间，统一保存为 UTC 秒。collected_at 是本地首次成功取得该条的时点，last_seen_at 是最后一次采到它的时点。离线重建使用原始响应的采集时间。回溯时可按 published 展示当时发布的内容，按 observed 还原系统当时能看见的内容。后补的帖子不能当作系统过去已见的数据。

核对作者数值 ID 后才入库。原帖、回复、带评论的引用分别为 original、reply、quote。兼有回复和引用时类型优先用 reply，同时保留两条关系。保留作者正文，不把引用对象或对话中其他人的文字拼入。纯转发缺少可靠的转发动作时间，保留在原始响应中，不把原作者的发帖时间当成研究者转发时间。媒体链接、转发、上下文、长文等原始结构可沿 raw_page 回查，不下载媒体文件或自动补全文章正文。没有做主题、情绪或 Attention 判断。

为避免置顶、回复上下文和转发旧帖造成误停，连续两个含本人帖的页面都早于起点时标记 crossed_start。timeline_end 表示返回末页。两者均描述翻页进度，无法保证全量历史。empty、interrupted、page_cap、cursor_loop、repeated_page、incomplete_cache、held、needs_review 分别提示空响应、请求中断、页数上限、重复游标、重复页面、缓存残缺、暂停采集或数据待复核。无记录的日期表示本次未采到，不能据此断言研究者没有发帖。首轮使用当前名单回溯，不代表过去每天都已经在观测这 50 人。

## 结果与后续调用

每次结果在 outputs/history/<起日>_<止日>[_批次]/ 下。index.html 可离线按日期、作者、帖子类型或分组筛选并回到原帖。posts.json 按发帖时间升序，适合下游批处理。daily.csv 逐日统计，coverage.csv 逐人列出页数、最早扫描时间和窗口内的发帖起止时间。summary.json 统计已入库和排除情况，纯转发、他人发言等排除项按响应行数统计。issues.json 记录异常或同 ID 冲突，不自动覆盖已存正文。

data/timelines/<窗口>/manifest.json 固定名单，<数值ID>/<页码>.json.gz 保存带请求来源、采集时间和游标的响应，progress.json 记录在线任务状态。不要将个人数据或原始分页文件直接提交公开仓库。

在 SQLite 中，tweets 以帖子 ID 去重，历史窗口通过 history_posts 关联，history_runs 记录名单版本和区间，history_coverage 记录各人的覆盖情况。主项目的研究者表以 xid_ 加数值 ID 关联。原有手工导入入口仍可使用。

```sql
SELECT tweet_id, researcher_id, created_at, post_type, author_text, url,
       reply_to_id, quoted_id
FROM historical_posts
WHERE window_id='2026-09-22_2026-12-21'
ORDER BY created_at, tweet_id;

SELECT outcome, count(*) AS authors, sum(post_count) AS posts
FROM history_coverage
WHERE window_id='2026-09-22_2026-12-21'
GROUP BY outcome;
```

多个批次可能包含相同帖子。统计单个窗口时限定 window_id，跨窗口时从 tweets 按 created_at 查询。
