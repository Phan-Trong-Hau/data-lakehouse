| # | Thử nghiệm | Delta (delta-rs) | Iceberg (pyiceberg) | Ghi chú |
|--:|---|---|---|---|
| 1 | Ghi 200k dòng, p50/5 (ms) | 13 | 131 |  |
| 2 | 200 commit nhỏ: ms/commit | 17.6 | 68.8 |  |
| 3 | Metadata sau 200 commit (file, KB) | 204, 265 | 604, 18185 | Iceberg chưa bật xoá metadata cũ, chưa expire snapshot |
| 4 | Đọc bảng 201 file nhỏ (ms) | 62 | 342 |  |
| 5 | MERGE 2.000 dòng vào 200k (ms, p50/3) | 33 | 438 | kết quả hai bên giống nhau: True |
| 6 | Đổi schema | thêm cột: được; đổi tên: cần column mapping, delta-rs ghi chưa thử được | thêm cột: được; đổi tên không ghi lại file: True |  |
| 7 | Đọc phiên bản đầu | 200000 dòng | 200000 dòng |  |
| 8 | Hai writer cùng snapshot | append: +10 dòng (cả hai vào); delete: từ chối (CommitFailedError) | append: cả hai vào |  |
| 9 | CDC từ bảng | CDF: {'update_preimage': 5, 'update_postimage': 5} | pyiceberg không có đọc changelog theo dòng |  |
| 10 | Gộp file nhỏ | 201 -> 1 file, 26 ms | pyiceberg có lệnh compact: False |  |
| 11 | Đổi phân vùng | phải ghi lại bảng | không ghi lại; lọc đúng 20/20 dòng |  |
| 12 | DuckDB extension đọc trực tiếp | 200010 dòng | 600 dòng |  |
