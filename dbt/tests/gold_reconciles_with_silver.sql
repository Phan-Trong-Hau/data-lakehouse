SELECT 'activity' AS what
WHERE (SELECT coalesce(sum(events), 0) FROM {{ ref('fact_activity_daily') }})
   <> (SELECT count(*) FROM {{ ref('silver_activity') }})
UNION ALL SELECT 'seconds'
WHERE (SELECT coalesce(sum(seconds), 0) FROM {{ ref('fact_activity_daily') }})
   <> (SELECT coalesce(sum(duration_s), 0) FROM {{ ref('silver_activity') }})
UNION ALL SELECT 'assessment'
WHERE (SELECT count(*) FROM {{ ref('fact_assessment') }}) <> (SELECT count(*) FROM {{ ref('silver_assessment') }})
UNION ALL SELECT 'payment'
WHERE (SELECT coalesce(sum(amount_vnd), 0) FROM {{ ref('fact_payment') }})
   <> (SELECT coalesce(sum(amount_vnd), 0) FROM {{ ref('silver_payment') }})
