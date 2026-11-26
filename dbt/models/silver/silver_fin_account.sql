SELECT payer_ref, {{ lake_utils.clean_text('full_name') }} AS full_name,
       nullif(trim(dob), '')::DATE AS dob, {{ lake_utils.clean_text('phone') }} AS phone
FROM {{ source('bronze', 'finance_account') }}
{{ lake_utils.pick_one('payer_ref', lake_utils.to_utc('updated_at') ~ ' DESC') }}
