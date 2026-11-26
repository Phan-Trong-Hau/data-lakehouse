# Runbook: nạp lỗi và replay

| Lỗi (10 loại) | Kết cục |
|---|---|
| File rỗng, sai encoding, thiếu/thừa cột, CSV hỏng | Từ chối cả file; batch `failed` + lý do; byte gốc còn ở `landing/` |
| File cụt (sai checksum manifest) | Từ chối, không ghi gì; file đúng vẫn nạp được |
| Thiếu khoá, thiếu bắt buộc, sai thời gian, ngoài miền, sai số cột của dòng | Dòng vào quarantine nguyên văn + lý do |
| Cùng nội dung, tên khác | Trả kết quả cũ |
| Dữ liệu trễ | Nhận; Silver tính lại khoá bị chạm |

**Đối soát:** `Ingestor.reconcile(ds)`: `unexplained` phải bằng 0.
**Replay sau khi sửa luật:** sửa contract (tăng version), gọi `Ingestor.replay(ds)`; gọi lại vô hại.
**Mất `meta.db`:** nạp lại toàn bộ landing; token trong Delta chặn trùng.
**Mất file Bronze:** `incidents.drill._rebuild_bronze` dựng lại từ `landing/`.
