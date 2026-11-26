# ADR-001: Delta Lake làm table format

**Trạng thái:** chấp nhận cho Q1–Q2. **Đo:** [labs/tableformat/results.md](../../labs/tableformat/results.md) (`uv run python -m labs.tableformat.run`).

**Bối cảnh.** Một máy, không JVM, ghi từ Python, đọc bằng DuckDB; cần commit kèm batch_id, merge, CDC (Q3).

**Phương án.** Delta qua delta-rs 1.7; Iceberg qua pyiceberg + catalog SQLite.

| Tiêu chí | Kết quả trên máy này |
|---|---|
| Ghi 200k dòng | Delta 13 ms, Iceberg 131 ms |
| 200 commit nhỏ | 17,6 so với 68,8 ms/commit; metadata 265 KB so với 18,2 MB (Iceberg để mặc định) |
| Đọc 201 file nhỏ | 62 so với 342 ms |
| MERGE 2.000 vào 200k | 33 so với 438 ms, cùng kết quả |
| Đổi schema | Cả hai thêm được cột; Iceberg đổi tên không ghi lại file |
| Hai writer | Cả hai: append vào cả; Delta từ chối hai delete cùng dòng |
| CDC | Delta có CDF; pyiceberg không có đọc changelog |
| Vận hành | Delta gộp 201 thành 1 file; pyiceberg chưa có compact |
| Đổi phân vùng | Iceberg không phải ghi lại; Delta phải ghi lại |
| Engine | DuckDB đọc được cả hai |

**Quyết định.** Delta. Lý do quyết định là `txn` action (token nạp idempotent sống qua checkpoint), CDF và commit rẻ.

**Phản biện.** Đây là so *hai thư viện Python*, không phải hai định dạng trên Spark/Trino; pyiceberg là bản thuần Python. Iceberg thắng về đổi tên cột, đổi phân vùng, nhiều engine ghi. Metadata 18 MB có thể giảm bằng cấu hình mà lab chưa thử.

**Đổi ý khi** cần nhiều engine cùng ghi, hoặc phải đổi phân vùng của bảng trăm triệu dòng.
