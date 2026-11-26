-- Giảng viên: Số sinh viên có điểm trung bình dưới 50 theo khoá?
SELECT course, count(*) FROM (SELECT course_key, student_key FROM gold.fact_assessment GROUP BY 1,2 HAVING avg(score) < 50) JOIN gold.dim_course USING (course_key) GROUP BY 1 ORDER BY 1
