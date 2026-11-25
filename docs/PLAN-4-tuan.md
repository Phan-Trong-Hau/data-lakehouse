# VIN-07: Nền tảng dữ liệu Lakehouse (4 tuần, 1 người)

Nhịp: 5 ngày/tuần, 4–6 giờ/ngày. Ngày thứ 6 để bù và viết lại điều đã học.

**Sản phẩm cuối:** dữ liệu học tập từ nhiều nguồn được nạp, làm sạch thành hồ sơ 360° của sinh viên; có phân quyền, truy vết, dashboard và trợ lý hỏi đáp chỉ được chạy SQL đã qua kiểm tra.

## Kiến trúc

```mermaid
flowchart LR
  S[OULAD CSV + CRM giả + log học tập giả] --> B[Bronze]
  B --> V[Silver] --> G[Gold 360]
  G --> SEM[Semantic layer]
  SEM --> GATE[Cổng kiểm tra SQL] --> Q[DuckDB]
  Q --> API[FastAPI] --> UI[Next.js]
  AG[LangGraph agent] --> GATE
  DG[Dagster] -.điều phối.-> B & V & G
```

| Phần | Chọn | Vì sao |
|---|---|---|
| Object store | MinIO (tương thích S3) | Tách lưu trữ khỏi tính toán |
| Định dạng bảng | Delta Lake (delta-rs) | ACID, time travel, đúng hướng đề |
| Engine | DuckDB | Vừa máy 15GB RAM; không cần Spark |
| Biến đổi | dbt-duckdb | Test, tài liệu, lineage |
| Điều phối | Dagster | Nhẹ, xoay quanh data asset |
| Đối sánh thực thể | Splink | Chấm được precision/recall |
| Lineage | sqlglot + dbt manifest | Lineage theo cột |
| Metadata, audit | Postgres | Catalog, người dùng, nhật ký |
| Agent | LangGraph, LLM qua API, Ollama dự phòng | Máy chỉ có GPU 4GB |

**Rủi ro kỹ thuật phải thử ở D1:** dbt-duckdb đọc/ghi Delta trên MinIO. Nếu ghi Delta từ dbt không ổn: dbt tạo bảng, một bước Python ghi Delta.

**Khác đề:** đề ghi Fabric/Databricks; bản này dùng mã nguồn mở. Nếu nộp chấm, hỏi mentor trước.
**Bỏ qua:** EdNet, Power BI, SSO, Kubernetes.

## Tuần 1: Lakehouse chạy được

| Ngày | Việc | Xong khi | Tự trả lời được |
|---|---|---|---|
| D1 | Repo, Compose (MinIO, Postgres), thử dbt + Delta | Ghi và đọc lại 1 bảng Delta | Parquet khác Delta chỗ nào? |
| D2 | Tải OULAD, kiểm tra giấy phép; sinh CRM giả có trùng, sai tên, thiếu mã | Có 3 nguồn và file đáp án khớp người | Vì sao cần đáp án? |
| D3 | Bronze: nạp tăng dần, batch_id, checksum, idempotent | Chạy 2 lần không trùng dòng | Idempotent là gì? |
| D4 | Silver: ép kiểu, chuẩn hoá, SCD2 cho sinh viên | dbt build xanh | Khi nào dùng SCD2? |
| D5 | Gold: fact học tập, dim, bảng student_360 | 5 câu hỏi nghiệp vụ trả lời được | Star schema để làm gì? |

## Tuần 2: Độ tin cậy

| Ngày | Việc | Xong khi | Tự trả lời được |
|---|---|---|---|
| D6 | Dagster: asset, lịch, retry, backfill | Backfill 1 kỳ từ giao diện | Retry an toàn khi nào? |
| D7 | Đối sánh thực thể bằng Splink | Có precision/recall so với đáp án | Đánh đổi ngưỡng ra sao? |
| D8 | Kiểm tra chất lượng + cách ly dòng xấu | Dòng xấu vào quarantine, có lý do | Chặn hay cho qua? |
| D9 | Data contract, phát hiện đổi schema | Đổi cột làm pipeline dừng đúng chỗ | Breaking change là gì? |
| D10 | Lineage theo cột, phân tích tác động | Chọn 1 cột, ra bảng bị ảnh hưởng | Lineage từ AST hơn regex chỗ nào? |

## Tuần 3: Quản trị và AI

| Ngày | Việc | Xong khi | Tự trả lời được |
|---|---|---|---|
| D11 | Đăng nhập, vai trò admin / analyst / lecturer | Test quyền xanh | Xác thực khác phân quyền? |
| D12 | RLS/CLS bằng viết lại AST + che PII | 20 truy vấn vượt quyền đều bị chặn | Vì sao không nối chuỗi SQL? |
| D13 | Semantic layer YAML: metric, dimension, join | Một metric chỉ có một định nghĩa | Metric lệch giữa báo cáo vì đâu? |
| D14 | Cổng SQL: chỉ SELECT, allowlist, ước lượng byte quét, timeout, LIMIT | Truy vấn đắt bị từ chối kèm lý do | Ước lượng chi phí từ đâu? |
| D15 | Agent: hỏi → chọn metric → SQL → cổng → chạy → trả lời | Số trong câu trả lời khớp 100% kết quả | Vì sao agent không nối thẳng DB? |

DuckDB không có RLS sẵn. Cổng D12/D14 là ranh giới bảo mật: người dùng không được nối thẳng DuckDB hay MinIO; engine chạy read-only và tắt truy cập file ngoài. Viết test tấn công: subquery, CTE, UNION, read_parquet, ATTACH, COPY.

## Tuần 4: Vận hành và chứng minh

| Ngày | Việc | Xong khi | Tự trả lời được |
|---|---|---|---|
| D16 | Giao diện: catalog, chất lượng, lineage | Demo 3 trang | - |
| D17 | Giao diện: hỏi đáp, hồ sơ 360°, audit log | 2 vai trò thấy dữ liệu khác nhau | Audit cần ghi gì? |
| D18 | Đánh giá Text-to-SQL: 60 câu, 20 câu giữ riêng | Bảng execution accuracy theo độ khó | Vì sao giữ riêng? |
| D19 | Hiệu năng: partition, compaction, trước/sau; drift giữa kỳ | Có số đo, không chỉ cảm nhận | Small files hại gì? |
| D20 | CI, deploy có HTTPS, README, ADR, video | Người lạ chạy được theo README | - |

## Chỉ số phải báo cáo
Precision/recall đối sánh; tỷ lệ lỗi chèn được bắt; thời gian chạy và byte quét trước/sau; số truy vấn vượt quyền lọt qua (mục tiêu 0); execution accuracy trên tập giữ riêng.

## Trễ thì cắt theo thứ tự
Drift (D19) → trang lineage (giữ API) → SCD2. Không cắt: D8, D12, D14, D18.
