PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS researchers(
  id TEXT PRIMARY KEY, handle TEXT NOT NULL UNIQUE COLLATE NOCASE,
  institution TEXT, verification_url TEXT, inclusion_reason TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS targets(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL,
  sector TEXT, registry_version TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS target_aliases(
  target_id TEXT NOT NULL REFERENCES targets(id), alias TEXT NOT NULL COLLATE NOCASE,
  PRIMARY KEY(target_id, alias)
);
-- All timestamps are UTC with second precision. Preserve the first observation.
CREATE TABLE IF NOT EXISTS tweets(
  id TEXT PRIMARY KEY, researcher_id TEXT NOT NULL REFERENCES researchers(id),
  author_text TEXT NOT NULL, url TEXT NOT NULL, created_at TEXT NOT NULL,
  collected_at TEXT NOT NULL, last_seen_at TEXT NOT NULL, raw_json TEXT NOT NULL,
  CHECK(created_at <= collected_at AND collected_at <= last_seen_at)
);
CREATE INDEX IF NOT EXISTS by_date ON tweets(created_at, researcher_id);
CREATE TABLE IF NOT EXISTS attention_events(
  id INTEGER PRIMARY KEY, tweet_id TEXT NOT NULL REFERENCES tweets(id),
  target_id TEXT REFERENCES targets(id), surface TEXT NOT NULL, question TEXT,
  role TEXT NOT NULL CHECK(role IN ('focus','context')),
  action TEXT NOT NULL CHECK(action IN ('mention','discuss','test','build')),
  stance TEXT NOT NULL, relation TEXT NOT NULL, evidence TEXT NOT NULL,
  decision TEXT NOT NULL CHECK(decision IN ('accept','reject','needs_review')),
  extracted_at TEXT NOT NULL, version TEXT NOT NULL,
  CHECK(decision <> 'accept' OR target_id IS NOT NULL)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_decision ON attention_events(
  tweet_id,ifnull(target_id,''),surface,version
);
CREATE TABLE IF NOT EXISTS signals(
  id INTEGER PRIMARY KEY, as_of TEXT NOT NULL, mode TEXT NOT NULL, rule TEXT NOT NULL,
  target_id TEXT NOT NULL REFERENCES targets(id), metrics_json TEXT NOT NULL,
  generated_at TEXT NOT NULL, UNIQUE(as_of,mode,rule,target_id)
);
CREATE TABLE IF NOT EXISTS signal_evidence(
  signal_id INTEGER REFERENCES signals(id) ON DELETE CASCADE,
  event_id INTEGER REFERENCES attention_events(id), PRIMARY KEY(signal_id,event_id)
);
CREATE TABLE IF NOT EXISTS run_logs(
  id INTEGER PRIMARY KEY, source TEXT NOT NULL, finished_at TEXT NOT NULL,
  input_count INTEGER NOT NULL, inserted_count INTEGER NOT NULL
);
