-- Data Admin: Số sự kiện theo thứ trong tuần?
SELECT weekday, sum(events) FROM gold.fact_activity_daily JOIN gold.dim_date USING (date_key) GROUP BY 1 ORDER BY 1
