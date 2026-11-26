{# dbt snapshot records when WE saw a change (processing time). Kept next to the hand-written
   SCD2, which uses effective time, to show the difference (docs/adr/005). #}
{% snapshot account_snapshot %}
{{ config(unique_key='lms_ref', strategy='check', check_cols=['full_name', 'email', 'dob']) }}
SELECT * FROM {{ ref('silver_account') }}
{% endsnapshot %}
