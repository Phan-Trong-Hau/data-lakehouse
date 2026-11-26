# Diễn tập sự cố tự động (máy sinh, seed 20261125)

Thời gian máy, không phải thời gian người. Người viết lỗi cũng viết bộ dò.

| Sự cố | Mong đợi | Phát hiện | Đúng | MTTD s | MTTR s | Sạch sau | Số liệu đúng sau khôi phục |
|---|---|---|---|--:|--:|---|---|
| duplicate_delivery | (tự hấp thụ) | - | True | 1.2 | 1.2 | True | True |
| lost_metadata | metadata_lost | metadata_lost | True | 0.9 | 95.6 | True | True |
| wrong_merge | identity_disagrees | identity_disagrees | True | 1.3 | 1.3 | True | True |
| served_tampered | served_differs_from_silver | served_differs_from_silver | True | 1.2 | 1.2 | True | True |
| unit_change | unit_suspect | unit_suspect | True | 1.2 | 27.3 | True | True |
| bronze_file_deleted | data_file_missing | data_file_missing | True | 0.1 | 27.4 | True | True |
| missing_day | file_not_ingested | file_not_ingested | True | 1.9 | 8.1 | True | True |
| corrupt_file | file_rejected | file_rejected | True | 1.3 | 1.2 | True | True |
