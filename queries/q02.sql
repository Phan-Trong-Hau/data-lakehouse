-- Analyst: Tổng giờ học theo khoá?
SELECT course, sum(seconds) FROM gold.fact_activity_daily JOIN gold.dim_course USING (course_key) GROUP BY 1 ORDER BY 1
