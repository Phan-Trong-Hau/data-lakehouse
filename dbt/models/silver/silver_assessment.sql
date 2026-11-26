{# Decimals, not doubles: a float sum depends on row order. #}
SELECT submission_id, student_ref, {{ lake_utils.clean_code('course') }} AS course, assessment,
       {{ lake_utils.to_utc('submitted_at') }} AS submitted_at, score::DECIMAL(9, 4) AS score
FROM {{ source('bronze', 'lms_assessment') }}
{{ lake_utils.pick_one('submission_id', lake_utils.to_utc('submitted_at') ~ ' DESC') }}
