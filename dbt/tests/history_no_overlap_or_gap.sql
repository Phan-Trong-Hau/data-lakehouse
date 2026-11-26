{% for m, k in [('silver_student_history', 'student_id'), ('silver_enrollment_history', 'enrollment_id')] %}
SELECT {{ k }} AS key FROM (
  SELECT {{ k }}, valid_from, valid_to,
         lead(valid_from) OVER (PARTITION BY {{ k }} ORDER BY valid_from) AS nxt
  FROM {{ ref(m) }})
WHERE valid_from >= valid_to OR coalesce(nxt, TIMESTAMP '9999-12-31') <> valid_to
{{ 'UNION ALL' if not loop.last }}
{% endfor %}
