{# Text timestamp to naive UTC. No offset in the text means Vietnam local time (the contract). #}
{% macro to_utc(col) -%}
(CASE WHEN regexp_matches({{ col }}, '(Z|[+-]\d\d:\d\d)$')
      THEN {{ col }}::TIMESTAMPTZ AT TIME ZONE 'UTC'
      ELSE ({{ col }}::TIMESTAMP AT TIME ZONE 'Asia/Ho_Chi_Minh') AT TIME ZONE 'UTC' END)
{%- endmacro %}

{% macro local_date(col) -%}
(({{ col }} AT TIME ZONE 'UTC') AT TIME ZONE 'Asia/Ho_Chi_Minh')::DATE
{%- endmacro %}

{# Trim, collapse spaces, compose Unicode: 'Huế' typed two ways becomes one value. #}
{% macro clean_text(col) -%}
nullif(regexp_replace(trim(nfc_normalize({{ col }})), '\s+', ' ', 'g'), '')
{%- endmacro %}

{% macro clean_code(col) -%}
upper(trim({{ col }}))
{%- endmacro %}

{# One winner per key. _checksum then batch and row make the order total, so input order is
   irrelevant; a window without a full tiebreak would not be deterministic. #}
{% macro pick_one(key, order) -%}
QUALIFY row_number() OVER (PARTITION BY {{ key }}
  ORDER BY {{ order }}, _checksum, _batch_id, _row_no) = 1
{%- endmacro %}

{% macro surrogate(col) -%}
CASE WHEN {{ col }} IS NULL THEN 'unknown' ELSE md5({{ col }}) END
{%- endmacro %}

{# SCD2 half-open [valid_from, valid_to). Ordered by effective time, source order, then LSN.
   Versions at the same instant: the last one wins, the rest would be empty intervals. #}
{% macro scd2(relation, key, attrs) -%}
WITH last_at_instant AS (
  SELECT * FROM {{ relation }}
  QUALIFY row_number() OVER (PARTITION BY {{ key }}, effective_at
    ORDER BY change_seq DESC, coalesce(_lsn, 0) DESC, _checksum, _batch_id, _row_no) = 1
), changed AS (
  SELECT *, lag(({{ attrs | join(', ') }})) OVER w IS NOT DISTINCT FROM ({{ attrs | join(', ') }})
            AND row_number() OVER w > 1 AS same
  FROM last_at_instant WINDOW w AS (PARTITION BY {{ key }} ORDER BY effective_at)
)
SELECT {{ key }}, {{ attrs | join(', ') }}, effective_at AS valid_from,
       coalesce(lead(effective_at) OVER (PARTITION BY {{ key }} ORDER BY effective_at),
                TIMESTAMP '9999-12-31') AS valid_to
FROM changed WHERE NOT same
{%- endmacro %}
