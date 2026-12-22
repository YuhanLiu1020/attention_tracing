-- This is an early watch, not the three-condition strong alert.
SELECT target_date, topic_id, topic, breadth, active_authors,
       mean_share, baseline_share, mean_share-baseline_share AS delta, momentum, strong_ratio
FROM attention_metrics_daily
WHERE baseline_state='ready' AND target_date BETWEEN :start AND :end
  AND active_authors>=:min_active AND breadth>=:min_breadth
  AND momentum>=:min_momentum AND mean_share-baseline_share>=:min_delta
ORDER BY target_date, topic_id;

