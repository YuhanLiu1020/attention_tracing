-- Do not rank against a future post or an unavailable thread.
WITH visible AS (
    SELECT *, row_number() OVER (
        PARTITION BY researcher_id,topic_id,conversation_id
        ORDER BY action_score DESC,posted_at,tweet_id,event_id
    ) AS pos
    FROM attributions
    WHERE post_date <= :target_date AND post_date >= date(:target_date,printf('-%d days',:current_days+13))
      AND available_at < date(:target_date,'+1 day')||'T00:00:00Z'
      AND (:mode='published' OR known_at < date(:target_date,'+1 day')||'T00:00:00Z')
      AND verified=1
)
INSERT INTO attention_votes_daily
SELECT :target_date,CASE WHEN post_date>=date(:target_date,printf('-%d days',:current_days-1))
                        THEN 'current' ELSE 'baseline' END,event_id
FROM visible WHERE pos=1;

