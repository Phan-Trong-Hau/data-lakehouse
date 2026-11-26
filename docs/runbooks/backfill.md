# Runbook: backfill

**Hợp đồng.** Đầu vào ghim phiên bản Silver lúc bắt đầu; cùng `run` id chạy lại là tiếp tục; kết quả
hoán đổi bằng **một** commit Delta nên reader thấy toàn cũ hoặc toàn mới; job hằng ngày thắng nếu đụng
cùng tháng (`Stale`).

1. Chọn tháng và `run` id. 2. `lakehouse.backfill.backfill(lake, months, run, workers=2)`.
3. Crash: gọi lại y hệt. 4. `Stale`: chạy lại với `run` id **mới** (đầu vào cũ không còn đúng).
5. Kiểm: `diagnose` không còn `served_differs_from_silver`.

Không xoá `staging/backfill/<run>` khi run chưa xong. Test: `tests/test_backfill.py`.
