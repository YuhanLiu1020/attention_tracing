WITH edges AS (
    SELECT v.period,a.researcher_id,a.topic_id,
           sum(a.action_score) AS score,max(a.action_score) AS peak,
           count(*) AS votes,sum(a.action_score>=2) AS strong_votes
    FROM attention_votes_daily v JOIN attributions a USING(event_id)
    WHERE v.target_date=:target_date AND a.post_date<=:target_date
    GROUP BY v.period,a.researcher_id,a.topic_id
), personal AS (
    SELECT *,sum(score) OVER (PARTITION BY period,researcher_id) AS total FROM edges
)
INSERT INTO attention_edges_daily
SELECT :target_date,e.period,e.researcher_id,e.topic_id,e.score,e.peak,e.total,
       1.0*e.score/e.total,e.votes,e.strong_votes,prev.peak_score,
       CASE WHEN e.period='current' THEN
           CASE WHEN prev.peak_score IS NULL THEN 'new'
                WHEN e.peak>prev.peak_score THEN 'upgrade' END END
FROM personal e LEFT JOIN attention_edges_daily prev
     ON prev.target_date=date(:target_date,'-1 day') AND prev.period='current'
     AND e.period='current' AND prev.researcher_id=e.researcher_id AND prev.topic_id=e.topic_id;

