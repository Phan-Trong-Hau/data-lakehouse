SELECT {{ lake_utils.surrogate('course') }} AS course_key, course, course_name, credits
FROM {{ ref('course') }}
UNION ALL SELECT 'unknown', 'UNKNOWN', '(không rõ)', NULL
