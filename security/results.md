# Tự pentest (máy sinh)

36/36 kiểm tra đạt. Tự kiểm, **không phải** đánh giá độc lập.

- đạt: nghe đúng 127.0.0.1
- đạt: không token: /v1/me
- đạt: không token: /v1/audit
- đạt: không token: /v1/catalog
- đạt: không token: /v1/student/x
- đạt: token trong URL không được nhận
- đạt: token sai 1 ký tự
- đạt: Host lạ (DNS rebinding)
- đạt: duyệt thư mục /../.env
- đạt: duyệt thư mục /..%2f.env
- đạt: duyệt thư mục /%2e%2e/%2e%2e/etc/passwd
- đạt: duyệt thư mục /.env
- đạt: duyệt thư mục //etc/passwd
- đạt: phương thức PUT
- đạt: phương thức DELETE
- đạt: phương thức PATCH
- đạt: phương thức TRACE
- đạt: phương thức OPTIONS
- đạt: thân 5 MB bị chặn
- đạt: query {"sql": "SELECT * FROM fact_payment"}
- đạt: query {"sql": "SELECT * FROM read_text('/etc/passwd')"}
- đạt: query {"sql": "COPY dim_student TO '/tmp/x'"}
- đạt: query {"sql": "ATTACH '/tmp/x'"}
- đạt: query {"metrics": ["revenue"]}
- đạt: query {"metrics": ["events"], "dims": ["full_name"]}
- đạt: giảng viên không đọc audit
- đạt: kiểm toán đọc được audit, chuỗi nguyên vẹn
- đạt: lỗi 404 không lộ gì
- đạt: token lộ: thu hồi có hiệu lực ngay
- đạt: …dưới 1 giây
- đạt: log không có token
- đạt: tệp trạng thái không có token
- đạt: khoá kho cũ đang dùng được
- đạt: khoá kho cũ bị vô hiệu sau 0.14 s
- đạt: khoá kho mới dùng được, quyền giữ nguyên
- đạt: .env đã cập nhật, vẫn 0600
