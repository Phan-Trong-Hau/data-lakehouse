# Data Lakehouse (VIN-07)

Lakehouse Bronze → Silver → Gold cho một trường đại học **giả lập**: nạp idempotent, lịch sử SCD2,
chất lượng, contract, đối sánh người hoàn tác được, lineage cột, phân tích tác động, cổng SQL.
Dữ liệu pipeline là **tổng hợp**; OULAD (CC BY 4.0) chỉ dùng cho profiling và lab Parquet.

Đã làm tuần 1–26; từng tuần và phần còn thiếu: [docs/STATUS.md](docs/STATUS.md).
Kế hoạch: [PLAN](docs/PLAN.md) · [SPEC](docs/SPEC.md) · [ARCHITECTURE](docs/ARCHITECTURE.md) · [ADR](docs/adr) · [BASELINE](docs/BASELINE.md).

## Chạy

Cần `uv`. Không cần Docker:

```bash
uv sync
make demo        # sinh dữ liệu (seed cố định) → nạp → dbt → 20 câu hỏi; khoảng 1 phút
make test        # ruff + pytest
uv run python -m quality.run 2024-03
uv run python -m identity.pipeline
uv run python -m lineage.traced
uv run python -m incidents.drill      # khoảng 5 phút
```

Với MinIO + Postgres (Docker, chỉ nghe 127.0.0.1, cổng 9100/9101/9110):

```bash
make up && make doctor && make itest && make down
```

## Bố cục

| Thư mục | Nội dung |
|---|---|
| `lakehouse/` | Nạp, contract, SCD, backfill, kho, cổng SQL, kiểm sức khoẻ |
| `contracts/` `dbt/` `queries/` | Contract YAML, model, 20 câu hỏi |
| `generator/` | Bộ sinh; đáp án ghi ra thư mục riêng |
| `quality/` `identity/` `lineage/` `tools/` | Chất lượng, đối sánh, lineage, CI và tác động |
| `orchestration/` `incidents/` `labs/` | Dagster, diễn tập, các lab có số đo |
