-- Analyst: Ghi danh hiệu lực theo khoá ở tuần 2024-04-01?
SELECT course, count(*) FROM gold.fact_enrollment_snapshot JOIN gold.dim_course USING (course_key) WHERE date_key = DATE '2024-04-01' AND status='enrolled' GROUP BY 1 ORDER BY 1
