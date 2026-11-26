# Runbook khôi phục

1. Dừng ghi (Dagster, consumer, API). 2. `backup.core.verify(<bản>)`. 3. `restore(<bản>, <thư mục trống>, <erasure.db mới nhất>)`.
4. `lakehouse.warehouse.build`, rồi `identity.pipeline.rebuild_gold`. 5. So 20 câu hỏi. 6. Áp lại `erase()` cho người trong sổ xoá.
7. Nạp lại file nguồn từ sau mốc sao lưu (an toàn vì token). 8. Catalog: `pg_restore`. 9. Đối chiếu `Audit.verify(mốc băm ngoài)`.

Quay lui một lần publish hỏng: `DeltaTable(...).restore(version - 1)`.
Biên bản diễn tập: `backup/results.md`. Diễn tập với **người khác bấm giờ: CHƯA LÀM**.
