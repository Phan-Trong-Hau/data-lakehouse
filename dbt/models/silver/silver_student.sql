{# SCD1: the latest version only, overwritten. #}
SELECT * EXCLUDE (valid_from, valid_to), valid_from AS updated_at
FROM {{ ref('silver_student_history') }} WHERE valid_to = TIMESTAMP '9999-12-31'
