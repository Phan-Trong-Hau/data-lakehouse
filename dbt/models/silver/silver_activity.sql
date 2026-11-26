{{ config(materialized='incremental', unique_key='event_id', incremental_strategy='delete+insert') }}
{# Late data: the watermark is load order, never event time. Every key touched by a new load is
   recomputed from all of Bronze, so incremental equals full refresh. #}
SELECT event_id, student_ref, {{ lake_utils.clean_code('course') }} AS course,
       {{ lake_utils.to_utc('occurred_at') }} AS occurred_at,
       {{ lake_utils.local_date(lake_utils.to_utc('occurred_at')) }} AS local_date,
       duration_s::DECIMAL(12, 3) AS duration_s, _batch_id, _load_seq
FROM {{ source('bronze', 'lms_activity') }}
{% if is_incremental() %}
WHERE event_id IN (SELECT event_id FROM {{ source('bronze', 'lms_activity') }}
                   WHERE _load_seq > (SELECT coalesce(max(_load_seq), 0) FROM {{ this }}))
{% endif %}
{{ lake_utils.pick_one('event_id', lake_utils.to_utc('occurred_at') ~ ' DESC') }}
