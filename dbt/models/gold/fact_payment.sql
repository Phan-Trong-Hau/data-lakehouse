{# Grain: one payment. #}
SELECT p.payment_id, {{ lake_utils.surrogate('l.entity_id') }} AS student_key,
       {{ lake_utils.local_date('p.paid_at') }} AS date_key, p.term, p.amount_vnd
FROM {{ ref('silver_payment') }} p
LEFT JOIN {{ ref('silver_identity_link') }} l ON l.system = 'finance' AND l.ref = p.payer_ref
