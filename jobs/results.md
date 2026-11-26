# Bảo trì bảng (máy sinh)

600k dòng, 300 commit. Tải máy 3.4; p95 chỉ để so tương đối.

| Trạng thái | File | MB | File chứa 1 sinh viên | p50 ms | p95 ms |
|---|--:|--:|--:|--:|--:|
| File nhỏ | 300 | 7.4 | 300 | 114 | 135 |
| Gộp (có writer) | 25 | 1.5 | 11 | 23 | 29 |
| Z-order theo student | 1 | 1.8 | 1 | 18 | 21 |

Gộp cạnh writer: 300 → 1 file; writer commit 24 lần, lỗi 0; đủ dòng: **True**.
Vacuum 0 giờ qua job: bị từ chối (retention must be at least 168 h (longest allowed read)).
Vacuum 0 giờ (cố tình bỏ qua job): reader mở trước đó **gãy** (FileNotFoundError); đó là lý do có sàn giữ file.
