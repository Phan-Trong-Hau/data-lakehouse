-- Cố vấn: Ngày 2024-05-31, theo khoá, bao nhiêu ghi danh còn hiệu lực mà sinh viên không hoạt động 14 ngày?
SELECT c.course, count(*) FROM silver.silver_enrollment_history h
JOIN silver.silver_identity_link l ON l.system='lms' AND l.ref=h.student_ref
JOIN gold.dim_course c ON c.course=h.course
WHERE h.status='enrolled' AND TIMESTAMP '2024-05-30 17:00:00' >= h.valid_from AND TIMESTAMP '2024-05-30 17:00:00' < h.valid_to
  AND NOT EXISTS (SELECT 1 FROM gold.fact_activity_daily f WHERE f.student_key=md5(l.entity_id)
      AND f.date_key BETWEEN DATE '2024-05-18' AND DATE '2024-05-31')
GROUP BY 1 ORDER BY 1
