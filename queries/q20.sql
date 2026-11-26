-- Cố vấn: Bao nhiêu sinh viên hoạt động cả tháng 1 lẫn tháng 5?
SELECT count(*) FROM (SELECT student_key FROM gold.fact_activity_daily WHERE month(date_key) IN (1,5) GROUP BY 1 HAVING count(DISTINCT month(date_key)) = 2)
