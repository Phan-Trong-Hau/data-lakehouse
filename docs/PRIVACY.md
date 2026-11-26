# Riêng tư

| Loại | Ví dụ | Ai thấy |
|---|---|---|
| Định danh trực tiếp | họ tên, email, điện thoại, ngày sinh | Cố vấn (sinh viên mình, chỉ họ tên), giảng viên (lớp mình, chỉ họ tên) |
| Bút danh | `student_key` gốc, mã nguồn | như trên; analyst thấy HMAC |
| Hành vi | giờ học, điểm, học phí | theo hàng được phép |
| Tổng hợp | nhóm ≥5 | admin, kiểm toán |

**Lưu giữ (chính sách, chưa có job tự xoá):** landing/Bronze 5 năm; quarantine 90 ngày; warehouse dựng lại; audit 2 năm; sao lưu 30 ngày; Kafka theo retention broker; WAL ≤128 MB.

**Xoá** (`privacy/erase.py`): phạm vi công bố là mọi tệp dưới data home (landing, Bronze, quarantine, Silver, Gold, serving, staging, ops, stream, warehouse, sổ gộp, sao lưu, lineage), kể cả phiên bản Delta cũ. Quét lại từng byte + giải nén Parquet/DuckDB: 0 kết quả.

**Ngoài phạm vi, phải nói rõ với chủ thể:** hệ thống nguồn; topic Kafka và WAL còn trong hạn; phiên bản object cũ trên MinIO (bucket bật versioning; luồng xoá chỉ chạy trên đĩa cục bộ); dòng quarantine thiếu mã (không biết của ai); tên/điện thoại trùng người khác không bị tìm vì không phân biệt được; khu vực trống của ổ đĩa.
API `POST /v1/privacy/erasure` chỉ ghi phiếu; người vận hành chạy `erase()` khi đã dừng ghi.
