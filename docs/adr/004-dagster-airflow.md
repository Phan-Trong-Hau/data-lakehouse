# ADR-004: Dagster thay vì Airflow

**Bối cảnh.** Pipeline có sản phẩm là bảng theo ngày, tháng, kỳ; máy 15 GB RAM dùng chung.

| | Dagster 1.13 (đã chạy) | Airflow (**không chạy**, theo tài liệu) |
|---|---|---|
| Đơn vị | Asset + partition; hỏi được "ngày nào chưa có" | Task; từ bản 3 có asset |
| Test | `materialize()` trong pytest, không cần server (3 test) | Cần dựng scheduler/DB |
| Kill giữa chừng | SIGKILL ở ngày 4: chạy lại đúng ngày 4–6 (`tests/test_orchestration.py`) | Tương đương theo task instance |
| Cộng đồng, người vận hành | Nhỏ hơn | Lớn hơn nhiều |

So Airflow chỉ dựa tài liệu nên cột phải là **chưa kiểm chứng**.

**Quyết định.** Dagster; mã thật nằm trong `lakehouse/`, `orchestration/` chỉ bọc lại nên đổi bộ điều phối không phải viết lại. **Đổi ý khi** đội vận hành đã có Airflow.

**Hệ quả.** Mỗi asset một việc; pool giới hạn 1 bước; tối đa 2 run. Daemon/UI chưa chạy dài ngày.
