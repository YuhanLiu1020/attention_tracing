-- This database is also consumed by the existing judgment and replay modules.
CREATE INDEX IF NOT EXISTS tweets_by_user_time ON tweets(researcher_id, created_at, id);
CREATE TABLE IF NOT EXISTS history_runs (
  window_id TEXT PRIMARY KEY, start_utc TEXT NOT NULL, end_utc TEXT NOT NULL,
  panel_version TEXT NOT NULL, imported_at TEXT NOT NULL,
  CHECK(start_utc < end_utc)
);
CREATE TABLE IF NOT EXISTS history_coverage (
  window_id TEXT NOT NULL REFERENCES history_runs,
  researcher_id TEXT NOT NULL REFERENCES researchers,
  outcome TEXT NOT NULL, page_count INTEGER NOT NULL, earliest_scanned TEXT,
  post_count INTEGER NOT NULL, error TEXT, PRIMARY KEY(window_id,researcher_id)
);
CREATE TABLE IF NOT EXISTS history_posts (
  window_id TEXT NOT NULL REFERENCES history_runs,
  tweet_id TEXT NOT NULL REFERENCES tweets(id),
  PRIMARY KEY(window_id,tweet_id)
);
CREATE VIEW IF NOT EXISTS historical_posts AS
SELECT w.window_id, t.id AS tweet_id,t.researcher_id,r.handle,t.created_at,
       substr(t.created_at,1,10) AS published_day,t.author_text,t.url,
       json_extract(t.raw_json,'$.post_type') AS post_type,
       json_extract(t.raw_json,'$.reply_to_id') AS reply_to_id,
       json_extract(t.raw_json,'$.quoted_id') AS quoted_id,
       t.collected_at,t.last_seen_at
FROM history_posts w JOIN tweets t ON w.tweet_id=t.id JOIN researchers r ON r.id=t.researcher_id;
