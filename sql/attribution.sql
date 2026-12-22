-- Filter by both known content and availability BEFORE conversation deduplication.
WITH ready AS (
 SELECT *,
  row_number() OVER (
    PARTITION BY researcher_id, conversation_id, target_id
    ORDER BY strength DESC, created_at ASC, event_id ASC
  ) AS choice
 FROM decisions
 WHERE verdict='eligible' AND created_at<=:until AND available_at<=:until
   AND (:mode='published' OR (observed_at<=:until AND extracted_at<=:until))
)
SELECT * FROM ready WHERE choice=1 ORDER BY created_at,event_id;

