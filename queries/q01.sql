-- Cố vấn: Mỗi tháng có bao nhiêu sinh viên hoạt động?
SELECT month(date_key) AS m, count(DISTINCT student_key) FROM gold.fact_activity_daily GROUP BY 1 ORDER BY 1
