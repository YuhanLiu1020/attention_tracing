-- End-of-day snapshot. Filter first, aggregate second. UTC dates are inclusive.
WITH eligible AS (
  SELECT e.id AS event_id, t.researcher_id, r.institution, e.target_id, k.name,
         date(t.created_at) AS day, t.url, e.evidence, e.relation,
         CASE e.action WHEN 'mention' THEN 1 WHEN 'discuss' THEN 2
                       WHEN 'test' THEN 3 WHEN 'build' THEN 4 END AS depth
  FROM attention_events e JOIN tweets t ON t.id=e.tweet_id
  JOIN researchers r ON r.id=t.researcher_id JOIN targets k ON k.id=e.target_id
  WHERE e.decision='accept' AND e.role='focus' AND e.version=:version
    AND date(t.created_at) BETWEEN date(:as_of,'-34 days') AND :as_of
    AND (:mode='published' OR
         (date(t.collected_at)<=:as_of AND date(e.extracted_at)<=:as_of))
),
ranked AS (
  SELECT *, row_number() OVER (
    PARTITION BY researcher_id,target_id,day ORDER BY depth DESC,event_id
  ) AS rn FROM eligible
)
SELECT *, CAST((julianday(:as_of)-julianday(day))/7 AS INTEGER) AS week_no
FROM ranked WHERE rn=1 ORDER BY day, researcher_id, target_id;
