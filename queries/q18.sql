-- Analyst: Trung bình số lần nộp bài mỗi sinh viên có nộp?
SELECT round(count(*) / count(DISTINCT student_key), 6) FROM gold.fact_assessment
