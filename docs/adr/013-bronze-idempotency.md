# ADR-013: Nạp Bronze đúng-một-lần trong thực tế


Delta và Postgres không commit chung được. Token batch nằm trong **`txn` action** của commit Delta.
Bản đầu tìm token trong lịch sử commit; lịch sử bị dọn sau checkpoint nên có thể nạp trùng.
`txn` được mang trong checkpoint; test `test_token_survives_log_cleanup` xoá hẳn log JSON và meta.

Quarantine không có cờ "đã xử lý": dòng mở = quarantine trừ các `(batch,row_no)` đã có ở Bronze. Một
nguồn sự thật, không lệch sau crash. Phương trình: `rows_in = bronze + quarantine còn mở`.

Nếu crash xảy ra giữa Bronze và quarantine rồi contract đổi, dòng không có trong Bronze vào quarantine
với lý do `rejected_by_earlier_contract`, không mất.

**Giới hạn:** hai file khác ngày nhưng cùng nội dung là một lô (đúng về dữ liệu, dễ gây bất ngờ).
Nạp khoảng 110 ms/file do mở log Delta nhiều lần; chưa tối ưu.
