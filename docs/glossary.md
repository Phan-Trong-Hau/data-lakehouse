# Từ điển (15 thuật ngữ)

| Thuật ngữ | Định nghĩa dùng trong code |
|---|---|
| Sinh viên | Một `entity_id` trong `silver_identity_link`; chưa nối thì mỗi mã nguồn là một entity |
| Sinh viên hoạt động | Có ≥1 sự kiện LMS hợp lệ trong khoảng ngày (giờ Việt Nam) |
| Sự kiện học | Một `event_id` sau khi bỏ trùng |
| Ngày học | Ngày theo giờ Việt Nam, không phải UTC |
| Giờ học | Tổng `duration_s`; không suy ra thời gian chú ý thật |
| Ghi danh | Một sinh viên, một khoá, một kỳ |
| Bỏ học phần | Trạng thái ghi danh cuối là `withdrawn` |
| Bảo lưu | Trạng thái CRM hiện tại là `leave` |
| Điểm trung bình | Trung bình các lần nộp; không có trọng số (nguồn không cấp) |
| Đã nộp học phí | Có ≥1 `payment` cho kỳ; không so với số phải nộp |
| Kỳ | `2024-1` là tháng 1–6, `2024-2` là tháng 7–12 |
| Giờ hiệu lực | Lúc thay đổi có thật ở nguồn; khác giờ nạp |
| Dữ liệu trễ | Đến ở lô sau dù giờ sự kiện/hiệu lực trước đó |
| Lô (batch) | Nguồn + nội dung file (sha256); tên file không phải danh tính |
| Khoá lạ | Mã khoá không có trong danh mục; vẫn giữ, gắn `UNKNOWN` |
