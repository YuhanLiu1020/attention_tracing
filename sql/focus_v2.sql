-- Use one dimension at a time. Cut off evidence BEFORE deduplicating conversations.
WITH visible AS (
 SELECT * FROM decisions
 WHERE verdict IN ('eligible','proposed') AND role='focus' AND action<>'mention'
   AND created_at<=:until AND available_at<=:until
   AND (:mode='published' OR (:mode='observed' AND observed_at<=:until AND extracted_at<=:until))
), targets AS (
 SELECT event_id, 'concept' AS dimension, concept_id AS focus_id, concept AS label
 FROM visible WHERE concept_id IS NOT NULL
 UNION ALL
 SELECT event_id,'entity',entity_id,canonical FROM visible
 WHERE entity_id IS NOT NULL AND verdict='eligible'
 UNION ALL
 SELECT event_id,'subsector',sector||'/'||leaf,sector||'/'||leaf FROM visible
 WHERE concept_id IS NOT NULL AND verdict='eligible' AND leaf<>'new'
), ranked AS (
 SELECT v.*,t.dimension,t.focus_id,t.label,
   row_number() OVER w AS rn,
   first_value(created_at) OVER timeline AS first_at,
   json_group_array(event_id) OVER timeline AS evidence_events
 FROM targets t JOIN visible v USING(event_id)
 WINDOW w AS (PARTITION BY researcher_id,conversation_id,dimension,focus_id
               ORDER BY strength DESC,created_at,event_id),
        timeline AS (PARTITION BY researcher_id,conversation_id,dimension,focus_id
               ORDER BY created_at,event_id ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING)
)
SELECT researcher_id,handle,conversation_id,dimension,focus_id,label,first_at,
       event_id,created_at AS evidence_at,action,relation,evidence_events
FROM ranked WHERE rn=1 ORDER BY first_at,event_id,dimension;
