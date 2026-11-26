# ADR-003: DuckDB, và khi nào đổi

**Đo:** `labs/query/results.md`, `labs/engines/results.md`, `labs/capacity/results.md`.
**NOT RUN:** Trino, Spark, quy mô M (100 triệu) và L: không đủ RAM cạnh tiến trình khác, không thuê máy. Vì vậy ADR này **không** có bằng chứng phân tán.

DuckDB và DataFusion cho cùng kết quả 5/5 câu ở 10,66 triệu dòng. DataFusion nhanh hơn cả 5 trong lab, nhưng dùng 8 luồng và đọc Delta trực tiếp còn DuckDB 2 luồng qua PyArrow: không kết luận engine nào nhanh hơn.

**Quyết định.** DuckDB, nhúng trong tiến trình: khoá truy cập ngoài được, trần RAM, không mở cổng mạng.
**Điểm nghẽn thật là cổng**, không phải engine: mỗi truy vấn chép bảng được phép vào một DuckDB riêng.
**Đổi ý khi** bảng Gold được phép vượt khoảng 1/4 RAM máy chủ, hoặc cần nhiều nút.
