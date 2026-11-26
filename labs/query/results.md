# Query lab (máy sinh)

DuckDB 2 luồng, 1,2 GB, 5 lần nóng, tải máy 3.1. 'same' = chênh dưới 15%.

| # | So sánh | Đoán nhanh hơn | A ms | B ms | Thực tế | |
|--:|---|---|--:|--:|---|---|
| 1 | lọc rồi gộp hay gộp rồi lọc: optimizer đẩy bộ lọc qua GROUP BY có cột lọc | same | 11 | 12 | same |  |
| 2 | đọc 1 cột hay mọi cột: columnar chỉ đọc cột cần | A | 7 | 76 | A |  |
| 3 | join nhỏ-lớn và lớn-nhỏ: optimizer chọn bên build | same | 123 | 125 | same |  |
| 4 | gộp trước join: gộp trước tạo nhiều nhóm, tốn hơn join trực tiếp với bảng nhỏ | B | 98 | 181 | A | đoán sai |
| 5 | count distinct đúng hay xấp xỉ: HLL không giữ tập | B | 42 | 27 | B |  |
| 6 | top 10 hay sort hết: Top-N giữ heap nhỏ | A | 6 | 2146 | A |  |
| 7 | semi join hay join + distinct: join nhân dòng rồi mới bỏ trùng | A | 74 | 645 | A |  |
| 8 | chuỗi hay số làm khoá nhóm: nối chuỗi từng dòng mất từ điển | A | 28 | 174 | A |  |
| 9 | window hay tự join max: window phải phân vùng và giữ mọi dòng | B | 101 | 104 | same | đoán sai |
| 10 | OR hay UNION: một lượt quét | A | 15 | 8 | B | đoán sai |

Đoán đúng 7/10.

## EXPLAIN 10 câu (toán tử, gốc trước)

| # | A | B |
|--:|---|---|
| 1 | Projection → Hash Group By → Projection → Projection → Seq Scan | Projection → Hash Group By → Projection → Projection → Projection → Projection → Hash Group By → Projection → Projection → Seq Scan |
| 2 | Ungrouped Aggregate → Projection → Seq Scan | Ungrouped Aggregate → Projection → Seq Scan |
| 3 | Ungrouped Aggregate → Hash Join → Seq Scan → Seq Scan | Ungrouped Aggregate → Hash Join → Seq Scan → Seq Scan |
| 4 | Hash Group By → Projection → Hash Join → Projection → Seq Scan → Hash Group By → Projection → Projection → Seq Scan | Hash Group By → Projection → Hash Join → Seq Scan → Seq Scan |
| 5 | Ungrouped Aggregate → Projection → Hash Group By → Projection → Projection → Seq Scan | Ungrouped Aggregate → Projection → Seq Scan |
| 6 | Projection → Order By → Projection → Hash Join → Seq Scan → Top N → Seq Scan | Filter → Projection → Window → Seq Scan |
| 7 | Ungrouped Aggregate → Hash Join → Seq Scan → Seq Scan | Ungrouped Aggregate → Projection → Hash Group By → Projection → Projection → Projection → Hash Join → Seq Scan → Seq Scan |
| 8 | Projection → Hash Group By → Projection → Projection → Seq Scan | Hash Group By → Projection → Seq Scan |
| 9 | Ungrouped Aggregate → Projection → Hash Join → Seq Scan → Projection → Hash Group By → Projection → Projection → Seq Scan | Ungrouped Aggregate → Hash Join → Seq Scan → Projection → Hash Group By → Projection → Projection → Seq Scan |
| 10 | Ungrouped Aggregate → Filter → Seq Scan | Ungrouped Aggregate → Hash Group By → Projection → Union → Seq Scan → Seq Scan |

## Ép spill

| memory_limit | ms | Ghi tạm MB | Kết quả |
|---|--:|--:|---|
| 1200MB | 713 | 0 (sau khi xong) | đúng |
| 300MB | 549 | 0 (sau khi xong) | đúng |
| 120MB | 856 | 13 (sau khi xong) | đúng |
| 40MB | 1079 | 0 (sau khi xong) | OutOfMemoryException |
