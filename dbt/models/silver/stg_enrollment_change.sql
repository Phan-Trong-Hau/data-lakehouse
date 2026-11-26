SELECT enrollment_id, student_ref, {{ lake_utils.clean_code('course') }} AS course, term, status,
       {{ lake_utils.to_utc('effective_at') }} AS effective_at, change_seq::BIGINT AS change_seq,
       _lsn, _checksum, _batch_id, _row_no
FROM {{ source('bronze', 'lms_enrollment') }}
