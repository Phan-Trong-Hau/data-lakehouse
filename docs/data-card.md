# Data card (tuần 2)

**OULAD** — Open University Learning Analytics Dataset (Kuzilek, Hlosta, Zdrahal, 2017).

| Mục | Giá trị |
|---|---|
| Nguồn tải | UCI Machine Learning Repository, bộ 349 (nơi lưu trữ công khai do tác giả gửi). Link zip trên trang OU trả **404** ngày 2026-11-25 |
| Giấy phép | CC BY 4.0 (trang UCI dẫn tới creativecommons.org/licenses/by/4.0). Được dùng và chia sẻ, phải ghi công |
| Tệp | 46.748.244 byte, sha256 `f2ed1902616c1fe8d2824d872c0b7d2d72be435bf0124d077044fe4be2c6d3e4` |
| Lưu ở | `data/oulad/` (gitignore; không phát tán lại trong repo) |
| Đơn vị ngày | Số ngày tính từ đầu khoá; âm là trước khai giảng |
| Riêng tư | Đã ẩn danh bởi tác giả; không thử định danh lại |
| Dùng ở đây | Profiling (tuần 2) và lab Parquet (tuần 4). Pipeline chạy bằng **dữ liệu tổng hợp** |

Profiling: [labs/oulad/profile.md](../labs/oulad/profile.md), chạy `uv run python -m labs.oulad.profile`.
Phát hiện đáng kể (đoán trật 4/15 giả thuyết):
- `studentVle` **không có khoá**: 5 cột tưởng là khoá có 2.195.960 dòng trùng, trong đó 787.170 dòng trùng hoàn toàn. Nhiều dòng cùng ngày cùng trang là hợp lệ hay lỗi thì tài liệu không nói; phải cộng `sum_click`, không được bỏ trùng.
- 93 người `Withdrawn` không có ngày huỷ; 9 người không `Withdrawn` lại có.
- `imd_band` lẫn hai định dạng (3.516 dòng thiếu `%`, là `10-20`).
- 29.440 dòng click sau ngày huỷ.

**Dữ liệu tổng hợp** (`generator/`): người, tên, điện thoại, email đều bịa; seed cố định; mọi con số
hiệu năng và chất lượng trên dữ liệu này **không suy ra được cho trường thật**. Biết là dễ hơn thật:
chất lượng đối sánh gần hoàn hảo ở kịch bản thường (xem `identity/results.md`).
