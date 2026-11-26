-- Cố vấn: 10 sinh viên học nhiều giờ nhất?
SELECT entity_id, sum(seconds) AS s FROM gold.fact_activity_daily JOIN gold.dim_student USING (student_key) GROUP BY 1 ORDER BY s DESC, 1 LIMIT 10
