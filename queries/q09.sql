-- Kiểm toán: Học phí thu theo kỳ?
SELECT term, sum(amount_vnd)::BIGINT FROM gold.fact_payment GROUP BY 1 ORDER BY 1
