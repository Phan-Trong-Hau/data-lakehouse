{# Grain: one submission. Scores average, never add. #}
SELECT s.submission_id, {{ lake_utils.surrogate('l.entity_id') }} AS student_key,
       coalesce(c.course_key, 'unknown') AS course_key,
       {{ lake_utils.local_date('s.submitted_at') }} AS date_key, s.assessment, s.score
FROM {{ ref('silver_assessment') }} s
LEFT JOIN {{ ref('silver_identity_link') }} l ON l.system = 'lms' AND l.ref = s.student_ref
LEFT JOIN {{ ref('dim_course') }} c ON c.course = s.course
