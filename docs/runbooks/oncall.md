# Người trực

| Cảnh báo | Kênh | Xem trước | Cầm máu |
|---|---|---|---|
| freshness | page | `health.diagnose`, batch `failed` | Gắn nhãn dữ liệu cũ, nạp lại |
| query burn 14,4x/6x | page | audit: TIMEOUT/QUERY_ERROR | Giảm trần, tắt vai gây tải |
| quality block | page | `ops/dq_result` | Dừng publish |
| volume | ticket/page | quarantine, nguồn | Hỏi nguồn |
| cost | ticket | audit theo actor | Hạ trần byte |

Kênh là **giả lập** (file jsonl). Không cảnh báo theo CPU. `uv run pytest tests/test_ops.py` chạy 6 sự cố mẫu.
