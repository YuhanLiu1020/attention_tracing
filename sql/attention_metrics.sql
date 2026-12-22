-- Divide by ALL active researchers in each period, including zeros for this topic.
WITH edges AS (
    SELECT * FROM attention_edges_daily WHERE target_date=:target_date
), counts AS (
    SELECT count(DISTINCT CASE WHEN period='current' THEN researcher_id END) n,
           count(DISTINCT CASE WHEN period='baseline' THEN researcher_id END) b
    FROM edges
), topics AS (
    SELECT topic_id,min(topic) topic
    FROM attention_votes_daily JOIN attributions USING(event_id)
    WHERE target_date=:target_date AND post_date<=:target_date GROUP BY topic_id
), totals AS (
    SELECT topic_id,
        sum(period='current') AS breadth,sum(period='baseline') AS baseline_breadth,
        total(CASE WHEN period='current' THEN attention_share END) AS cs,
        total(CASE WHEN period='baseline' THEN attention_share END) AS bs,
        sum(CASE WHEN period='current' THEN strong_votes ELSE 0 END) AS strong,
        sum(CASE WHEN period='current' THEN votes ELSE 0 END) AS votes,
        count(CASE WHEN change='new' THEN 1 END) AS entrants,
        count(CASE WHEN change='upgrade' THEN 1 END) AS upgrades
    FROM edges GROUP BY topic_id
), shares AS (
    SELECT *,coalesce(cs/nullif(n,0),0.0) AS cur,coalesce(bs/nullif(b,0),0.0) AS base,
           coalesce(1.0*strong/nullif(votes,0),0.0) AS strong_ratio
    FROM totals JOIN topics USING(topic_id) CROSS JOIN counts
), measured AS (
    SELECT *,cur/nullif(base,0) AS momentum,
           CASE WHEN :target_date < date(:begin,printf('+%d days',:current_days+13)) THEN 'warmup'
                WHEN b=0 THEN 'no_authors' WHEN base=0 THEN 'new_topic' ELSE 'ready' END AS state
    FROM shares
)
INSERT INTO attention_metrics_daily
SELECT :target_date,topic_id,topic,breadth,baseline_breadth,n,b,cur,base,momentum,
       strong,votes,strong_ratio,entrants,upgrades,state,
       CASE WHEN state='ready' AND breadth>=:min_breadth AND momentum>=:min_momentum
                 AND strong_ratio>=:min_strong THEN 1 ELSE 0 END
FROM measured;

