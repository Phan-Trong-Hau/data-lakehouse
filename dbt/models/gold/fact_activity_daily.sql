{# Grain: student x course x local day. Additive: events, seconds. #}
SELECT {{ lake_utils.surrogate('l.entity_id') }} AS student_key,
       coalesce(c.course_key, 'unknown') AS course_key, a.local_date AS date_key,
       count(*) AS events, sum(a.duration_s) AS seconds
FROM {{ ref('silver_activity') }} a
LEFT JOIN {{ ref('silver_identity_link') }} l ON l.system = 'lms' AND l.ref = a.student_ref
LEFT JOIN {{ ref('dim_course') }} c ON c.course = a.course
GROUP BY ALL
