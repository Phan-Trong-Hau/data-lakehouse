SELECT payment_id, payer_ref, term, amount::BIGINT AS amount_vnd,
       {{ lake_utils.to_utc('paid_at') }} AS paid_at
FROM {{ source('bronze', 'finance_payment') }}
{{ lake_utils.pick_one('payment_id', lake_utils.to_utc('paid_at') ~ ' DESC') }}
