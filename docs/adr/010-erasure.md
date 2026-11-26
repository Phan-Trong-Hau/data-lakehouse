# ADR-010: Xoá một người

`DELETE + VACUUM` **không đủ**: log Delta giữ min/max từng file, test chứng minh mã sinh viên còn trong JSON. Vì vậy dựng lại bảng từ `landing/` đã lược, giữ token và vị trí đọc, bỏ thư mục cũ (mất time travel của bảng). Sổ xoá chỉ giữ HMAC; nạp sau và CDC sau đó bị lược trước khi chạm đĩa; khôi phục bản sao lưu phải áp lại sổ.

Đánh đổi: dừng ghi trong lúc chạy; chi phí tỷ lệ với cả kho chứ không với một người. **Đổi ý khi** kho lớn: mã hoá theo khoá từng người rồi huỷ khoá (crypto-shredding).
