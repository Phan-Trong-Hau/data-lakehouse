{# One row per entity. If a wrong merge puts two CRM records together, the lowest id supplies the
   attributes and n_crm shows it. #}
WITH crm AS (
  SELECT l.entity_id, s.*, count(*) OVER (PARTITION BY l.entity_id) AS n_crm
  FROM {{ ref('silver_student') }} s
  JOIN {{ ref('silver_identity_link') }} l ON l.system = 'crm' AND l.ref = s.student_id
  QUALIFY row_number() OVER (PARTITION BY l.entity_id ORDER BY s.student_id) = 1
)
SELECT {{ lake_utils.surrogate('e.entity_id') }} AS student_key, e.entity_id,
       g.value AS full_name, g.source AS full_name_source,
       crm.city, crm.program, crm.status, coalesce(crm.n_crm, 0) AS n_crm
FROM (SELECT DISTINCT entity_id FROM {{ ref('silver_identity_link') }}) e
LEFT JOIN crm ON crm.entity_id = e.entity_id
LEFT JOIN {{ ref('silver_golden') }} g ON g.entity_id = e.entity_id AND g.attr = 'full_name' 
UNION ALL BY NAME
SELECT 'unknown' AS student_key, NULL AS entity_id, '(không rõ)' AS full_name, 0 AS n_crm
