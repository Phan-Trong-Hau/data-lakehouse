SELECT 'activity' AS f, count(*) AS n FROM {{ ref('fact_activity_daily') }} GROUP BY student_key, course_key, date_key HAVING count(*) > 1
UNION ALL
SELECT 'snapshot', count(*) FROM {{ ref('fact_enrollment_snapshot') }} GROUP BY enrollment_id, date_key HAVING count(*) > 1
UNION ALL
SELECT 'identity', count(*) FROM {{ ref('silver_identity_link') }} GROUP BY system, ref HAVING count(*) > 1
