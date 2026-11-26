SELECT entity_id, attr FROM {{ ref('silver_golden') }} GROUP BY 1, 2 HAVING count(*) > 1
