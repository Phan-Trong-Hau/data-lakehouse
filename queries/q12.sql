-- Analyst: Sinh viên active theo thành phố ở 2024-06-30?
SELECT city, count(*) FROM silver.silver_student_history WHERE status='active' AND TIMESTAMP '2024-06-29 17:00:00' >= valid_from AND TIMESTAMP '2024-06-29 17:00:00' < valid_to GROUP BY 1 ORDER BY 1
