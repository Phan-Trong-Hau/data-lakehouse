# CDC thật: giết consumer (máy sinh)

- 100 lần SIGKILL, 11425 lệnh ghi ở nguồn (có rollback), 582 commit Delta lúc bị giết.
- Bảng cuối bằng nguồn: **True** (276 dòng sống); khoá trùng: **0**.
- 331 khoá, mỗi khoá một partition: True; LSN tăng trong từng khoá: True. Đọc gộp 3 partition có 11 chỗ LSN giảm: không có thứ tự toàn cục.
- Độ trễ: xem `latency.md`. Dòng độ trễ của lần chạy này bị bỏ vì sai: khoá thử đã có sẵn từ lần chạy trước nên "thấy" ngay.
- Nguồn thêm cột: sự kiện vào DLQ với lý do ['unknown_column:nick'], luồng không dừng.
