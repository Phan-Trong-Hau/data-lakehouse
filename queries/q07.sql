-- Giảng viên: Điểm trung bình theo khoá và bài?
SELECT course, assessment, round(avg(score), 6) FROM gold.fact_assessment JOIN gold.dim_course USING (course_key) GROUP BY 1,2 ORDER BY 1,2
