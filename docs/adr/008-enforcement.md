# ADR-008: Thực thi quyền

`lakehouse/gate.py` giữ nguyên là ranh giới: allowlist nút AST, thay bảng bằng subquery đã lọc. `gateway/service.py` **bọc ngoài**, chỉ thêm hạn chế: danh tính, bảng được giao, che định danh **trước khi** vào engine, nạp đúng cột được nhắc, dò bảng bằng parser thứ hai (DuckDB), trần chi phí, audit trước khi trả.

Vì sao chỉ viết lại SQL là chưa đủ: nếu viết lại sót một nút, engine vẫn cầm bảng đầy đủ. Ở đây engine chỉ cầm hàng và cột đã được phép, nên lỗi viết lại không lộ thêm cột hay hàng ngoài quyền.

Analyst thấy hàng bút danh (HMAC, khác khoá theo cấu hình); admin kỹ thuật và kiểm toán chỉ thấy số tổng hợp, nhóm ≥5.
**Còn lại (đã ghi, chưa chặn):** trừ hai tổng; thời gian chạy; bút danh ổn định cho phép lần theo một người trong phạm vi analyst.
