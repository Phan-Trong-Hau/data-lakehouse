-- Analyst: Số phiên bản hồ sơ mới (thay đổi thật) theo tháng hiệu lực?
SELECT month(valid_from + INTERVAL 7 HOUR) AS m, count(*) FROM (SELECT *, row_number() OVER (PARTITION BY student_id ORDER BY valid_from) AS n FROM silver.silver_student_history) WHERE n > 1 GROUP BY 1 ORDER BY 1
