# Bất thường theo mùa (máy sinh)

thresholds.json sha256 ad95f212a02c. Giữ riêng: 30 chuỗi mới, năm 2024.

| Bộ dò | Ngưỡng | Precision | Recall | F1 | Cảnh báo/chuỗi/năm | Trễ TB (ngày) | drop | spike | outage | shift | slow_leak |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| static | 2 | 0.13 | 0.26 | 0.17 | 14.6 | 0.0 | 0/58 | 22/42 | 32/34 | 0/40 | 0/35 |
| robust_z | 3 | 0.18 | 0.21 | 0.19 | 8.1 | 0.2 | 7/58 | 13/42 | 17/34 | 4/40 | 3/35 |
| seasonal | 3.5 | 0.33 | 0.80 | 0.46 | 17.8 | 0.5 | 46/58 | 35/42 | 34/34 | 35/40 | 17/35 |
