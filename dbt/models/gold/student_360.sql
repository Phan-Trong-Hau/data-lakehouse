{# Grain: student x snapshot date. Each fact is aggregated before the join, so nothing fans out. #}
{% set as_of = "DATE '" ~ var('as_of') ~ "'" %}
WITH act AS (
  SELECT student_key, sum(seconds) AS seconds, max(date_key) AS last_active
  FROM {{ ref('fact_activity_daily') }} WHERE date_key <= {{ as_of }} GROUP BY student_key
), sc AS (
  SELECT student_key, avg(score) AS avg_score, count(*) AS submissions
  FROM {{ ref('fact_assessment') }} WHERE date_key <= {{ as_of }} GROUP BY student_key
), pay AS (
  SELECT student_key, sum(amount_vnd) AS paid_vnd
  FROM {{ ref('fact_payment') }} WHERE date_key <= {{ as_of }} GROUP BY student_key
)
SELECT {{ as_of }} AS snapshot_date, d.student_key, d.entity_id, coalesce(act.seconds, 0) AS seconds,
       act.last_active, sc.avg_score, coalesce(sc.submissions, 0) AS submissions,
       coalesce(pay.paid_vnd, 0) AS paid_vnd
FROM {{ ref('dim_student') }} d
LEFT JOIN act USING (student_key) LEFT JOIN sc USING (student_key) LEFT JOIN pay USING (student_key)
WHERE d.student_key <> 'unknown'
