SELECT lms_ref, {{ lake_utils.clean_text('full_name') }} AS full_name,
       lower({{ lake_utils.clean_text('email') }}) AS email,
       nullif(trim(dob), '')::DATE AS dob, {{ lake_utils.to_utc('updated_at') }} AS updated_at
FROM {{ source('bronze', 'lms_account') }}
{{ lake_utils.pick_one('lms_ref', lake_utils.to_utc('updated_at') ~ ' DESC') }}
