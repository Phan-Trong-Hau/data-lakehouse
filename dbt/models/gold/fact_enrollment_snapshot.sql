{# Grain: enrollment x week (Monday). Semi-additive: never sum across weeks. #}
WITH weeks AS (
  SELECT date_key AS week FROM {{ ref('dim_date') }} WHERE weekday = 1
)
SELECT h.enrollment_id, w.week AS date_key, {{ lake_utils.surrogate('l.entity_id') }} AS student_key,
       coalesce(c.course_key, 'unknown') AS course_key, h.term, h.status
FROM {{ ref('silver_enrollment_history') }} h
JOIN weeks w ON h.valid_from <= (w.week::TIMESTAMP - INTERVAL 7 HOUR)
            AND h.valid_to > (w.week::TIMESTAMP - INTERVAL 7 HOUR)
LEFT JOIN {{ ref('silver_identity_link') }} l ON l.system = 'lms' AND l.ref = h.student_ref
LEFT JOIN {{ ref('dim_course') }} c ON c.course = h.course
