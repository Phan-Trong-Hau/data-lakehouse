# Kiến trúc mục tiêu: Data Lakehouse

```mermaid
flowchart TB
  subgraph Nguon
    F[File OULAD] 
    P[(Postgres CRM/LMS)]
  end
  F --> I[Batch ingest]
  P --> D[Debezium] --> R[Redpanda] --> C[Consumer]
  I & C --> B[Bronze]
  B --> S[Silver] --> G[Gold]
  Q[Quarantine] -.replay.-> I
  I -.dòng lỗi.-> Q
  G --> SEM[Semantic layer] --> PEP[Cổng SQL + quyền] --> E[Query engine]
  AG[Agent] --> PEP
  E --> API --> UI
  O[Dagster] -.-> I & S & G
  M[(Catalog, lineage, audit)] --- PEP
```

## Thành phần và lý do

| Thành phần | Trách nhiệm | Nếu hỏng |
|---|---|---|
| MinIO | Giữ file dữ liệu | Dừng đọc/ghi; khôi phục từ bản sao |
| Table format | Commit, snapshot, schema | Reader đọc snapshot cũ |
| Catalog (Postgres) | Tên bảng, quyền, audit | Cổng SQL từ chối (fail closed) |
| Dagster | Lịch, partition, backfill | Dữ liệu cũ dần, truy vấn vẫn chạy |
| Debezium/Redpanda | Luồng thay đổi | WAL tích luỹ; phải có trần và cảnh báo |
| Engine | Thực thi | Khởi động lại, không giữ trạng thái |
| Cổng SQL | Ranh giới bảo mật duy nhất | Không ai truy vấn được |
| Agent | Biến câu hỏi thành truy vấn có kiểm tra | Vẫn dùng dashboard được |

## Mô hình dữ liệu
- **Bronze:** nguyên bản + `_source, _batch_id, _ingested_at, _checksum, _op, _lsn`.
- **Silver:** `student` (SCD2), `course`, `enrollment` (SCD2), `activity_event`, `assessment_result`, `payment`, `identity_link`.
- **Gold:** `fact_activity_daily`, `fact_assessment`, `fact_enrollment_snapshot`, `dim_student`, `dim_course`, `dim_date`, `student_360`.
- **Quản trị:** `contract, contract_version, dq_result, lineage_edge, metric, policy, audit_event, incident`.

## Bất biến
1. Không sửa Bronze, trừ quy trình xoá dữ liệu cá nhân có audit.
2. Mọi ghi đều idempotent theo khoá tự nhiên và phiên bản.
3. Mọi truy vấn người dùng đi qua cổng; engine không mở cổng mạng cho người dùng.
4. Không xác định được quyền thì từ chối.
5. Mỗi con số trên UI truy được về metric, query và snapshot.

## Cổng SQL
Danh tính → parse một câu SELECT → allowlist bảng/hàm → gắn quyền hàng/cột → tối ưu và ước lượng byte → kiểm tra trần → chạy read-only có timeout, trần bộ nhớ, tắt truy cập ngoài → giới hạn nhóm nhỏ → audit.

## ADR cần viết
001 Delta/Iceberg · 002 Catalog · 003 DuckDB và điểm chuyển · 004 Dagster/Airflow · 005 Kimball/Data Vault · 006 CDC · 007 Đối sánh · 008 Thực thi quyền · 009 Semantic layer · 010 Xoá dữ liệu · 011 LLM provider · 012 DR
