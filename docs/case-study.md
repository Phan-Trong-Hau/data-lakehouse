# Case study: một lakehouse cho trường đại học giả lập

Dữ liệu là **tổng hợp**, một người làm, một máy 15 GB RAM dùng chung. Mọi con số dưới đây có lệnh tái lập trong `docs/STATUS.md`.

## Làm được
- Nạp đúng một lần trong thực tế: token batch nằm trong commit Delta, sống qua checkpoint; 100 lần SIGKILL consumer CDC thật (Postgres → Debezium → Redpanda) vẫn khớp nguồn, 0 trùng.
- Quyền tới hàng/cột: cổng SQL cũ giữ nguyên, bọc thêm cắt bảng, che khoá, parser thứ hai, audit chuỗi băm; 103 ca tấn công + fuzz 10.000 câu, 0 lọt.
- Xoá một người được chứng minh bằng quét từng byte, kể cả log Delta.

## Thất bại và kết quả âm (giữ nguyên trong repo)
- Luật chất lượng: recall 0,912 rồi 0,907 trên biến thể mới, dưới mục tiêu 0,95.
- Ngưỡng đối sánh lần 1 nhận mọi cặp; lần 2 giữ precision nhưng recall thế giới thiếu trường 0,46.
- Bộ dò bất thường theo mùa precision 0,33.
- Ước lượng chi phí lần đầu thấp hơn thật 59/61 truy vấn; đã sửa cách nạp cột.
- `DELETE + VACUUM` không xoá được mã sinh viên khỏi log Delta.
- Kết quả NL2SQL trên tập dev rất cao vì tác giả viết cả câu hỏi lẫn prompt; con số đáng tin là tập khoá (`eval/results/locked.md`).

## Chưa làm (cần người)
Phỏng vấn người dùng, người khác chèn lỗi, thử UI 3 người, người lạ cài đặt, thi miệng, video. Cloud và M/L: không chạy theo quy định dự án.
