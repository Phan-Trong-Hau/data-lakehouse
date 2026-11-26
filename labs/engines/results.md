# DuckDB và DataFusion (máy sinh)

10,66 triệu dòng, DuckDB 2 luồng/1 GB, DataFusion mặc định (8 luồng); 5 lần nóng; tải máy 3.2.

| Câu | DuckDB ms | DataFusion ms | Cùng kết quả |
|---|--:|--:|---|
| tổng | 45 | 18 | True |
| lọc | 137 | 6 | True |
| nhóm ít | 172 | 43 | True |
| nhóm nhiều | 340 | 197 | True |
| distinct | 55 | 32 | True |

Không công bằng: số luồng khác nhau và DuckDB đọc qua PyArrow dataset. Trino/Spark và quy mô M: **NOT RUN** (RAM, không thuê máy). Giá mỗi query: không có, không thuê.
