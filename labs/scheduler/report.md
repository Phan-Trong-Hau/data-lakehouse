# Scheduler tự viết (tuần 14)

`core.py`; test trên Postgres thật: `make up && make itest` (`tests/test_scheduler.py`).

- Trạng thái và khoá ở Postgres; nhận việc bằng `FOR UPDATE SKIP LOCKED`, giờ của DB.
- 5 scheduler tranh nhau × 5 lượt: mỗi task chạy đúng một lần. SIGKILL ở từng task: lease hết hạn, tiến
  trình khác nhận tiếp. SIGSTOP quá lease rồi SIGCONT: fencing token chặn cả `effect` lẫn `finish`.
- Retry lùi theo cấp số nhân; hết lượt thì `failed`, hạ nguồn `upstream_failed`.

**Không hứa:** tác dụng phụ ngoài Postgres có thể chạy hai lần (worker đông cứng). `heartbeat` chạy
luồng riêng: task treo mà tiến trình sống sẽ giữ lease mãi, chưa có timeout cho task.
