SELECT d::DATE AS date_key, isodow(d) AS weekday, month(d) AS month,
       CASE WHEN month(d) <= 6 THEN year(d) || '-1' ELSE year(d) || '-2' END AS term
FROM generate_series(DATE '2023-12-31', DATE '2025-01-01', INTERVAL 1 DAY) t(d)
