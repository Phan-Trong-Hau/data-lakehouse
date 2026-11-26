SELECT student_id, {{ lake_utils.clean_text('full_name') }} AS full_name,
       nullif(trim(dob), '')::DATE AS dob, {{ lake_utils.clean_text('phone') }} AS phone,
       lower({{ lake_utils.clean_text('email') }}) AS email,
       {{ lake_utils.clean_text('city') }} AS city, {{ lake_utils.clean_code('program') }} AS program,
       status, {{ lake_utils.to_utc('effective_at') }} AS effective_at,
       change_seq::BIGINT AS change_seq, _lsn, _checksum, _batch_id, _row_no
FROM {{ source('bronze', 'crm_student') }}
