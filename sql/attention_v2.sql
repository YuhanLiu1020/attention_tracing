-- 'daily_focus' is a cutoff-safe snapshot, not the end-of-history mapping.
WITH events AS (
 SELECT *,cast((julianday(:day)-julianday(date(first_at)))/7 as integer) AS wk
 FROM daily_focus WHERE date(first_at) BETWEEN date(:day,'-34 days') AND :day
), votes AS (
 SELECT dimension,wk,researcher_id,focus_id,min(label) AS label,
        count(*)*1.0/sum(count(*)) OVER(PARTITION BY dimension,wk,researcher_id) AS vote
 FROM events GROUP BY dimension,wk,researcher_id,focus_id
), active AS (
 SELECT dimension,wk,count(DISTINCT researcher_id) AS n FROM votes GROUP BY dimension,wk
), weeks AS (
 SELECT dimension,wk,focus_id,min(label) AS label,sum(vote)/n AS share,count(*) AS breadth,n
 FROM votes JOIN active USING(dimension,wk) GROUP BY dimension,wk,focus_id
), history AS (
 SELECT dimension,count(*) AS observed_weeks FROM active WHERE wk>0 GROUP BY dimension
)
SELECT dimension,focus_id,min(label) AS label,
       max(CASE WHEN wk=0 THEN n END) AS active_authors,
       max(CASE WHEN wk=0 THEN share END) AS share,
       max(CASE WHEN wk=0 THEN breadth END) AS breadth,
       sum(CASE WHEN wk>0 THEN share ELSE 0 END)/4.0 AS baseline,
       sum(CASE WHEN wk>0 THEN breadth ELSE 0 END)/4.0 AS baseline_breadth,
       coalesce(observed_weeks,0) AS observed_weeks
FROM weeks LEFT JOIN history USING(dimension)
GROUP BY dimension,focus_id HAVING min(wk)=0 ORDER BY dimension,focus_id;
