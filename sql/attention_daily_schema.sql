PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS run_config(
    id INTEGER PRIMARY KEY CHECK(id=1), settings TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attributions(
    event_id TEXT PRIMARY KEY, researcher_id TEXT NOT NULL, handle TEXT NOT NULL,
    conversation_id TEXT NOT NULL, tweet_id TEXT NOT NULL, post_date TEXT NOT NULL,
    posted_at TEXT NOT NULL, available_at TEXT NOT NULL, collected_at TEXT NOT NULL,
    known_at TEXT NOT NULL, topic_id TEXT NOT NULL, topic TEXT NOT NULL,
    term_id TEXT NOT NULL, term TEXT NOT NULL, kind TEXT NOT NULL,
    action TEXT NOT NULL CHECK(action IN ('discuss','question','experiment','adopt','build')),
    action_score INTEGER GENERATED ALWAYS AS (CASE action WHEN 'experiment' THEN 2
                      WHEN 'adopt' THEN 3 WHEN 'build' THEN 4 ELSE 1 END) STORED,
    evidence_quote TEXT NOT NULL CHECK(length(trim(evidence_quote))>0),
    surface TEXT NOT NULL CHECK(length(trim(surface))>0 AND instr(evidence_quote,surface)>0),
    url TEXT NOT NULL, quote_start INTEGER NOT NULL CHECK(quote_start>=0),
    source_hash TEXT NOT NULL, verified INTEGER NOT NULL CHECK(verified=1),
    CHECK(date(posted_at)=post_date AND posted_at<=available_at AND posted_at<=collected_at),
    CHECK(known_at>=available_at AND known_at>=collected_at)
);
CREATE INDEX IF NOT EXISTS dated_attributions ON attributions(post_date,known_at);
CREATE TABLE IF NOT EXISTS daily_runs(
    target_date TEXT PRIMARY KEY, current_authors INTEGER NOT NULL, baseline_authors INTEGER NOT NULL,
    eligible INTEGER NOT NULL, emitted INTEGER NOT NULL, suppressed INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS attention_votes_daily(
    target_date TEXT NOT NULL, period TEXT NOT NULL, event_id TEXT NOT NULL REFERENCES attributions,
    PRIMARY KEY(target_date, period, event_id)
);
CREATE TABLE IF NOT EXISTS attention_edges_daily(
    target_date TEXT NOT NULL, period TEXT NOT NULL, researcher_id TEXT NOT NULL,
    topic_id TEXT NOT NULL, score INTEGER NOT NULL, peak_score INTEGER NOT NULL,
    total_score INTEGER NOT NULL, attention_share REAL NOT NULL, votes INTEGER NOT NULL,
    strong_votes INTEGER NOT NULL, previous_peak INTEGER, change TEXT,
    PRIMARY KEY(target_date, period, researcher_id, topic_id)
);
CREATE TABLE IF NOT EXISTS attention_metrics_daily(
    target_date TEXT NOT NULL, topic_id TEXT NOT NULL, topic TEXT NOT NULL,
    breadth INTEGER NOT NULL, baseline_breadth INTEGER NOT NULL,
    active_authors INTEGER NOT NULL, baseline_authors INTEGER NOT NULL,
    mean_share REAL NOT NULL, baseline_share REAL NOT NULL, momentum REAL,
    strong_votes INTEGER NOT NULL, votes INTEGER NOT NULL, strong_ratio REAL NOT NULL,
    new_authors INTEGER NOT NULL, upgraded_authors INTEGER NOT NULL,
    baseline_state TEXT NOT NULL, passes INTEGER NOT NULL, PRIMARY KEY(target_date,topic_id)
);
CREATE TABLE IF NOT EXISTS signals_log(
    target_date TEXT NOT NULL, topic_id TEXT NOT NULL, topic TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('emitted','suppressed')),
    reason TEXT NOT NULL, breadth INTEGER NOT NULL, momentum REAL NOT NULL,
    mean_share REAL NOT NULL, baseline_share REAL NOT NULL, strong_ratio REAL NOT NULL,
    previous_alert TEXT, previous_momentum REAL, changes_json TEXT NOT NULL,
    evidence_json TEXT NOT NULL, PRIMARY KEY(target_date,topic_id),
    FOREIGN KEY(target_date,topic_id) REFERENCES attention_metrics_daily
);
CREATE INDEX IF NOT EXISTS last_alert ON signals_log(topic_id,status,target_date);
CREATE VIEW IF NOT EXISTS alerts AS SELECT * FROM signals_log WHERE status='emitted';
CREATE TABLE IF NOT EXISTS deliveries(
    delivery_id TEXT PRIMARY KEY, target_date TEXT NOT NULL, delivered_at TEXT NOT NULL
);

