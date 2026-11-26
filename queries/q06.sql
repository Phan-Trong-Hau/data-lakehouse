-- Analyst: Tỷ lệ bỏ khoá theo khoá và kỳ?
SELECT course, term, round(avg((status='withdrawn')::INT), 6) FROM silver.silver_enrollment_history WHERE valid_to = TIMESTAMP '9999-12-31' GROUP BY 1,2 ORDER BY 1,2
