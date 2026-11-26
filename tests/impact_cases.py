"""20 changes with hand-written answers: (id, model, old text, new text, affected models, queries).

Text is replaced in the COMPILED SQL. 'affected' excludes the changed model itself.
Answers were written from the meaning of the models before running the tool.
"""

S, G = "silver.", "gold."
LMS = {"q01", "q02", "q03", "q04", "q05", "q16", "q20"}
CASES = [
    ("comment only", S + "silver_payment", "SELECT payment_id", "/* note */ SELECT payment_id",
     set(), set()),
    ("whitespace", G + "dim_course", "SELECT", "SELECT  ", set(), set()),
    ("payment amount", S + "silver_payment", "amount::BIGINT AS", "(amount::BIGINT * 2) AS",
     {G + "fact_payment", G + "student_360"}, {"q09", "q19"}),
    ("payment time", S + "silver_payment", "AS paid_at", "+ INTERVAL 1 HOUR AS paid_at",
     {G + "fact_payment", G + "student_360"}, set()),
    ("fact payment amount", G + "fact_payment", "p.amount_vnd", "p.amount_vnd + 1 AS amount_vnd",
     {G + "student_360"}, {"q09", "q19"}),
    ("score rounding", G + "fact_assessment", "s.score", "round(s.score) AS score",
     {G + "student_360"}, {"q07", "q08"}),
    ("silver score", S + "silver_assessment", "score::DECIMAL(9, 4)", "score::DECIMAL(9, 0)",
     {G + "fact_assessment", G + "student_360"}, {"q07", "q08"}),
    ("assessment label", G + "fact_assessment", "s.assessment", "lower(s.assessment) AS assessment",
     set(), {"q07"}),
    ("course name", G + "dim_course", "course_name, credits",
     "upper(course_name) AS course_name, credits", set(), set()),
    ("student city", S + "stg_student_change", "AS city", "|| '' AS city",
     {S + "silver_student_history", S + "silver_student", S + "silver_golden", G + "dim_student", G + "student_360"},
     {"q12", "q13", "q14", "q03"}),
    ("activity duration", S + "silver_activity", "duration_s::DECIMAL(12, 3)",
     "duration_s::DECIMAL(12, 0)", {G + "fact_activity_daily", G + "student_360"},
     {"q02", "q03", "q15"}),
    ("activity filter", S + "silver_activity", "QUALIFY", "WHERE course <> 'X' QUALIFY",
     {G + "fact_activity_daily", G + "student_360"}, LMS | {"q15"}),
    ("fact seconds", G + "fact_activity_daily", "sum(a.duration_s) AS", "sum(a.duration_s) / 60 AS",
     {G + "student_360"}, {"q02", "q03"}),
    ("fact events", G + "fact_activity_daily", "count(*) AS events",
     "count(DISTINCT a.event_id) AS events", set(), {"q04", "q16"}),
    ("snapshot status", G + "fact_enrollment_snapshot", "h.term, h.status",
     "h.term, upper(h.status) AS status", set(), {"q17"}),
    ("360 paid", G + "student_360", "coalesce(pay.paid_vnd, 0)", "coalesce(pay.paid_vnd, -1)",
     set(), set()),
    ("rename credits", G + "dim_course", "course_name, credits",
     "course_name, credits AS credit_points", set(), set()),
    ("drop paid_at", S + "silver_payment", "AS paid_at", "AS paid_time",
     {G + "fact_payment", G + "student_360"}, set()),
    ("fin account name", S + "silver_fin_account", "AS full_name", "|| '' AS full_name",
     {S + "silver_golden", G + "dim_student"}, set()),
    ("enrollment course", S + "stg_enrollment_change", "upper(trim(course))",
     "lower(trim(course))", {S + "silver_enrollment_history", G + "fact_enrollment_snapshot"},
     {"q05", "q06", "q11", "q15", "q17"}),
]
