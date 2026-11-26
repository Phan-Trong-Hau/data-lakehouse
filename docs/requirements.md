# Yêu cầu (tuần 1)

> Vai trò và câu hỏi dưới đây là **giả định**, chưa phỏng vấn người thật. Phỏng vấn: CHƯA LÀM
> (mẫu ở [interview-template.md](interview-template.md)).

## Vai trò

| Vai trò | Việc cần làm | Quyết định dựa vào dữ liệu | Mức nhạy cảm được xem |
|---|---|---|---|
| Data Admin | Giữ dữ liệu đúng và kịp | Dừng phát hành, backfill | Siêu dữ liệu, số tổng hợp |
| Analyst | So sánh khoá, kỳ | Đề xuất mở lớp, đổi chương trình | Định danh bị che |
| Giảng viên | Theo dõi điểm lớp mình | Ôn tập, gặp sinh viên | Lớp mình |
| Cố vấn học tập | Tìm người có nguy cơ bỏ | Gọi điện, hẹn gặp | Sinh viên mình phụ trách |
| Kiểm toán | Đối chiếu học phí | Yêu cầu giải trình | Số tổng hợp, audit |

## 20 câu hỏi

SQL: `queries/qNN.sql`. Kết quả kỳ vọng: `tests/oracle.py` (tính độc lập từ CSV).

| # | Vai trò | Grain kết quả | Độ tươi | Nhạy cảm | Quyết định | Ưu tiên |
|--:|---|---|---|---|---|---|
| 1 | Cố vấn | tháng | ngày | tổng hợp | Chọn tháng can thiệp | Phải có |
| 2 | Analyst | khoá | ngày | tổng hợp | Điều chỉnh tải học | Phải có |
| 3 | Cố vấn | sinh viên | ngày | cá nhân | Nhận diện người học quá nhiều | Nên có |
| 4 | Data Admin | thứ | ngày | tổng hợp | Chọn giờ bảo trì | Nên có |
| 5 | Cố vấn | khoá (as-of) | ngày | tổng hợp | Gọi nhóm im lặng | Phải có |
| 6 | Analyst | khoá × kỳ | tuần | tổng hợp | Rà khoá có tỷ lệ bỏ cao | Phải có |
| 7 | Giảng viên | khoá × bài | ngày | tổng hợp | Sửa đề | Phải có |
| 8 | Giảng viên | khoá | ngày | tổng hợp | Mở lớp phụ đạo | Phải có |
| 9 | Kiểm toán | kỳ | ngày | tổng hợp | Đối chiếu sổ | Phải có |
| 10 | Kiểm toán | một số | ngày | tổng hợp | Nhắc nợ | Phải có |
| 11 | Data Admin | khoá (as-of) | ngày | tổng hợp | Đối soát sĩ số | Phải có |
| 12 | Analyst | thành phố (as-of) | tuần | tổng hợp | Chọn nơi mở cơ sở | Nên có |
| 13 | Analyst | tháng | tháng | tổng hợp | Theo dõi đổi ngành/địa chỉ | Nên có |
| 14 | Cố vấn | một số | ngày | tổng hợp | Kế hoạch đón lại | Nên có |
| 15 | Cố vấn | trạng thái | kỳ | tổng hợp | Kiểm giả thuyết ít học thì bỏ | Nên có |
| 16 | Data Admin | một số | ngày | tổng hợp | Yêu cầu nguồn sửa mã | Phải có |
| 17 | Analyst | khoá × tuần | tuần | tổng hợp | Phân bổ trợ giảng | Nên có |
| 18 | Analyst | một số | kỳ | tổng hợp | Số bài tập hợp lý | Có thể |
| 19 | Kiểm toán | kỳ | kỳ | tổng hợp | Soi khoản bất thường | Nên có |
| 20 | Cố vấn | một số | tháng | tổng hợp | Đo giữ chân | Nên có |

## Không làm
Dữ liệu cá nhân thật; multi-region; tự viết query engine; công cụ BI đầy đủ; dự đoán điểm bằng ML.
