SELECT system, ref, entity_id FROM {{ source('identity', 'link') }}
