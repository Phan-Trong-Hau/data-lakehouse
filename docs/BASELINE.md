# Mốc v0.1 (tuần 13)

Máy 8 nhân, 15 GB RAM dùng chung (khoảng 3,5 GB trống; có tiến trình khác chạy cùng lúc), NVMe, DuckDB trần
1 GB/2 luồng, đĩa cục bộ + SQLite. Dữ liệu tổng hợp. Mỗi quy mô chạy **một lần**; truy vấn 5 lần nóng.
Lệnh: `uv run python -m labs.baseline.run 200 default` và `... 27500 S`. Số thô: `labs/baseline/*.json`.

| | default | S |
|---|--:|--:|
| Dòng vào / file | 75.068 / 374 | 8.407.270 / 374 |
| Quarantine | 1.136 | 138.823 |
| Nạp (s) | 41,8 | 145,7 |
| Nạp lại không đổi (s) | 0,7 | 2,1 |
| Bronze sang DuckDB (s) | 1,1 | 15,1 |
| dbt build + test (s) | 6,8 | 21,1 |
| Publish Delta (s) | 0,2 | 1,7 |
| 20 câu hỏi p50 / p95 / max (ms) | 2,1 / 4,5 / 4,9 | 3,2 / 28,0 / 108,6 |
| CSV / Bronze / Silver / Gold (MB) | 3,8 / 10,2 / 2,1 / 0,9 | 385,7 / 764,7 / 128,1 / 10,3 |
| RSS đỉnh tiến trình chính (MB) | 412 | **3.839** |
| Dòng không giải thích được | 0 | 0 |

Nhận xét: nạp nhiều file nhỏ bị chi phối bởi ~110 ms/file của Delta; Bronze to gấp 2 CSV vì mang checksum
từng dòng; RSS 3,8 GB ở S là do nạp + chép Bronze không dùng trần — điểm nghẽn đầu tiên khi lên M.
S thực đo là 8,4 triệu dòng, dưới mốc "khoảng 10 triệu" của PLAN (bộ sinh giảm mùa hè/cuối tuần).

## SLO sửa sau khi đo

| SLO | Cũ | Sau mốc |
|---|---|---|
| Batch ngày | Xong trước 06:00, 99% ngày | Giữ; **chưa đo 99%** vì chưa chạy nhiều ngày thật. Một ngày ở S dưới 1 phút |
| Truy vấn p95 | < 3 s ở M | Giữ cho M; ở S đặt 100 ms p95 |
| Chất lượng | ≥95% lỗi, <5% nhầm | Đo 0,912 đúng luật: **chưa đạt**; nhầm 0,09% đạt. Không hạ mục tiêu |
| Đối sánh | P ≥ 0,98 | Đạt trên dữ liệu tổng hợp; thêm yêu cầu đo ở thế giới khó |
| CDC, M/L, RPO/RTO | | Q3–Q4, chưa đo |
