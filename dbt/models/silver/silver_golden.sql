{# One value per entity and attribute: majority, then source priority, then text order.
   Same rule as identity.ledger.golden (a test compares them). Empty values never win. #}
WITH votes AS (
  SELECT 'crm' AS system, student_id AS ref, 'full_name' AS attr, full_name AS value, 1 AS prio
  FROM {{ ref('silver_student') }}
  UNION ALL SELECT 'lms', lms_ref, 'full_name', full_name, 2 FROM {{ ref('silver_account') }}
  UNION ALL SELECT 'finance', payer_ref, 'full_name', full_name, 3 FROM {{ ref('silver_fin_account') }}
  UNION ALL SELECT 'crm', student_id, 'dob', dob::VARCHAR, 1 FROM {{ ref('silver_student') }}
  UNION ALL SELECT 'lms', lms_ref, 'dob', dob::VARCHAR, 2 FROM {{ ref('silver_account') }}
  UNION ALL SELECT 'finance', payer_ref, 'dob', dob::VARCHAR, 3 FROM {{ ref('silver_fin_account') }}
  UNION ALL SELECT 'crm', student_id, 'phone', phone, 1 FROM {{ ref('silver_student') }}
  UNION ALL SELECT 'finance', payer_ref, 'phone', phone, 3 FROM {{ ref('silver_fin_account') }}
  UNION ALL SELECT 'crm', student_id, 'email', email, 1 FROM {{ ref('silver_student') }}
  UNION ALL SELECT 'lms', lms_ref, 'email', email, 2 FROM {{ ref('silver_account') }}
), counted AS (
  SELECT l.entity_id, v.attr, v.value, count(*) AS n, min(v.prio) AS prio
  FROM votes v JOIN {{ ref('silver_identity_link') }} l ON l.system = v.system AND l.ref = v.ref
  WHERE v.value IS NOT NULL AND v.value <> ''
  GROUP BY l.entity_id, v.attr, v.value
)
SELECT entity_id, attr, value, n AS votes,
       CASE prio WHEN 1 THEN 'crm' WHEN 2 THEN 'lms' ELSE 'finance' END AS source
FROM counted
QUALIFY row_number() OVER (PARTITION BY entity_id, attr ORDER BY n DESC, prio, value) = 1
