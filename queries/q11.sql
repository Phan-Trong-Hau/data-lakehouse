-- Data Admin: Số ghi danh hiệu lực đầu ngày 2024-03-15 theo khoá?
SELECT course, count(*) FROM silver.silver_enrollment_history WHERE status='enrolled' AND TIMESTAMP '2024-03-14 17:00:00' >= valid_from AND TIMESTAMP '2024-03-14 17:00:00' < valid_to GROUP BY 1 ORDER BY 1
