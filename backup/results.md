# Diễn tập khôi phục (máy sinh)

Dữ liệu demo (75 nghìn dòng), bản sao 20 MB, cùng máy, cùng đĩa; tải máy 8.8.

| Bước | Giây |
|---|--:|
| sao lưu (meta trước, bảng sau) | 0.6 |
| khôi phục + kiểm checksum | 0.6 |
| dựng lại kho và Gold | 14.2 |
| đối chiếu 20 câu hỏi | 0.1 |
| nguồn gửi lại file sau bản sao lưu | 0.1 |
| pg_dump | 0.4 |
| pg_restore | 0.3 |

- 20 câu hỏi giống hệt trước sự cố: **True**.
- Catalog Postgres khôi phục đủ dòng mọi bảng: **True** (8 bảng).
- Mất dữ liệu sau bản sao lưu: True (RPO = khoảng cách hai bản sao; lịch mỗi ngày → ≤24 giờ, **lịch chưa được cài**). Nguồn gửi lại thì vào lại: True.
- RTO máy đo: 15 s ở quy mô demo; mục tiêu ≤2 giờ chưa chứng minh ở S/M và chưa có máy thứ hai.
