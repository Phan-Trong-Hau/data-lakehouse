-- Kiểm toán: Khoản nộp lớn nhất và nhỏ nhất theo kỳ?
SELECT term, min(amount_vnd), max(amount_vnd) FROM gold.fact_payment GROUP BY 1 ORDER BY 1
