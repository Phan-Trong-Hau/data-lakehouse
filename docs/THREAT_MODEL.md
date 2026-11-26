# Threat model (tuần 39)

Tài sản: dữ liệu cá nhân (bịa), audit, khoá kho, khả năng phục vụ. Ngoài phạm vi: kẻ có root trên máy, vật lý, TLS (chỉ loopback).

| Luồng | STRIDE | Mối đe doạ | Biện pháp | Bằng chứng | Còn lại |
|---|---|---|---|---|---|
| Trình duyệt → API | S | Giả danh | Token ngẫu nhiên, lưu băm, hết hạn, đọc DB mỗi lần | `tests/test_api.py` | Không có MFA, không có SSO |
| | S | DNS rebinding | Kiểm Host | pentest | |
| | T/I | XSS | CSP `self`, không innerHTML, token chỉ trong RAM | test tĩnh | Chưa chạy trình duyệt thật |
| | D | Thân to, JSON lồng | Trần 20 KB | pentest | Không có rate limit |
| API → cổng | E | Vượt quyền hàng/cột | Gate + bảng đã cắt sẵn | 103 ca tấn công, fuzz 10.000 | Trừ hai tổng |
| | I | Lỗi lộ dữ liệu | Mã lỗi cố định, không kèm cause | test | Thời gian chạy |
| | D | Cross join, đệ quy | Trần tích dòng, timeout, 512 MB | test | Nạp bảng trước timeout |
| | R | Chối | Audit trước khi trả; không ghi được thì không trả | test | Admin máy cắt đuôi: cần mốc băm ngoài |
| Agent → cổng | E | Confused deputy | Chạy bằng quyền người hỏi | 24 kế hoạch độc × 2 vai | |
| Dữ liệu → mô hình | T | Injection | Không đưa dữ liệu vào prompt | test prompt giống nhau mọi người | Câu hỏi của người dùng vẫn lái được *lựa chọn* chỉ số |
| Nguồn → nạp | T | File giả | Checksum manifest, contract | `test_ingest` | Manifest không ký |
| Broker → consumer | T | Sự kiện giả | Chỉ loopback | | Không xác thực broker |
| Ứng dụng → MinIO | E | Lộ khoá | Tài khoản tối thiểu, diễn tập xoay khoá | `security/results.md` | Không TLS |
| CI | E | PR độc | `pull_request`, quyền đọc | file workflow | **Chưa chạy**; action ghim theo tag, không theo SHA |

Không có lỗi mức cao đang mở **theo tự kiểm**. Chưa có người ngoài kiểm.
