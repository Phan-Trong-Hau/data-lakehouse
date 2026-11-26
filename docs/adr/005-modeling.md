# ADR-005: Kimball star schema; không dùng Data Vault

Ba nguồn nhỏ, một người làm, 20 câu hỏi cố định: star schema trả lời cả 20 và không nhân dòng
(`tests/test_gold.py`). Data Vault tách hub/link/satellite, đáng giá khi nhiều đội cùng nạp và khoá
nghiệp vụ hay đổi; ở đây nó gấp ba số bảng mà Bronze bất biến đã giữ lịch sử thô.

**SCD2 viết tay, không dùng dbt snapshot** cho lịch sử nghiệp vụ: snapshot ghi lúc *mình thấy* thay
đổi, nên dữ liệu trễ sai chỗ. `account_snapshot` được giữ để đối chiếu.

**Grain lệch so với SPEC:** `fact_activity_daily` không có "loại hoạt động" và `clicks` vì nguồn tổng
hợp không có; dùng `events`, `seconds`. Thêm `fact_payment`.

**Số thập phân, không phải số thực:** test xáo thứ tự đã bắt được `avg(DOUBLE)` đổi theo thứ tự dòng.

**Đổi ý khi** có trên khoảng 10 nguồn hoặc phải truy vết từng thuộc tính theo nguồn.
