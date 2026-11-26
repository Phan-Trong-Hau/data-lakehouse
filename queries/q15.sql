-- Cố vấn: Giờ học trung bình của nhóm bỏ và nhóm hoàn thành (theo ghi danh)?
SELECT h.status, round(avg(coalesce(f.s, 0)), 4) FROM silver.silver_enrollment_history h
LEFT JOIN (SELECT student_ref, course, sum(duration_s) AS s FROM silver.silver_activity GROUP BY 1,2) f
  ON f.student_ref=h.student_ref AND f.course=h.course
WHERE h.valid_to = TIMESTAMP '9999-12-31' GROUP BY 1 ORDER BY 1
