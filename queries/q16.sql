-- Data Admin: Bao nhiêu sự kiện mang mã khoá không có trong danh mục?
SELECT sum(events)::BIGINT FROM gold.fact_activity_daily WHERE course_key='unknown'
