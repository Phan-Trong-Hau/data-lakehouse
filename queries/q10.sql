-- Kiểm toán: Bao nhiêu tài khoản tài chính chưa trả kỳ 2024-2?
SELECT count(*) FROM silver.silver_fin_account a WHERE NOT EXISTS (SELECT 1 FROM silver.silver_payment p WHERE p.payer_ref=a.payer_ref AND p.term='2024-2')
