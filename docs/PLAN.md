# VIN-07 Data Lakehouse: kế hoạch 12 tháng

Giả định: 1 người, 12–15 giờ/tuần, 52 tuần (khoảng 620–780 giờ). Trạng thái thật: [STATUS.md](STATUS.md).
Xem thêm: [SPEC.md](SPEC.md), từng buổi [Q1](weeks/Q1.md) [Q2](weeks/Q2.md) [Q3](weeks/Q3.md) [Q4](weeks/Q4.md), [ARCHITECTURE.md](ARCHITECTURE.md), [bản 4 tuần](PLAN-4-tuan.md).

## 1. Đích đến

Một nền tảng dữ liệu cho trường đại học giả lập: nhiều nguồn, batch và gần thời gian thực, hồ sơ 360°, quản trị được, hỏi đáp an toàn, chịu được sự cố và có số đo chi phí.

**Người dùng:** Data Admin, Analyst, Giảng viên, Cố vấn học tập, Kiểm toán.
**Ngoài phạm vi:** dữ liệu cá nhân thật, multi-region, tự viết query engine, BI tool đầy đủ.

**Năng lực sau 12 tháng:** giải thích và tự xây được storage layout, table format, orchestration, CDC/streaming, modeling, quality/contract, lineage, phân quyền, query engine, vận hành.

### Cách làm để thật sự lên tay
- Mỗi tuần: 30% đọc và thử nghiệm, 50% tự code, 20% đo và viết.
- AI được giải thích, review, sinh boilerplate. Bạn tự viết: model dữ liệu, merge/upsert, kiểm tra quyền, bộ đánh giá.
- Mỗi quyết định lớn có ADR gồm bối cảnh, phương án, số đo, lúc nào sẽ đổi ý.
- Không qua cổng quý nếu chưa tự vẽ lại hệ thống và trả lời được câu hỏi của quý.

## 2. Mục tiêu đo được

| Nhóm | Mục tiêu (hiệu chỉnh sau khi có mốc ở tuần 13) |
|---|---|
| Độ tươi | Batch xong trước 06:00 trong 99% ngày mô phỏng; CDC p95 dưới 5 phút |
| Đúng | Chạy lại không đổi kết quả; đối soát nguồn và Gold lệch 0 dòng không giải thích |
| Chất lượng | Bắt ≥95% lỗi chèn thuộc danh mục; dưới 5% cảnh báo nhầm |
| Đối sánh | Precision ≥0,98; recall báo kèm khoảng tin cậy |
| Bảo mật | 0 truy vấn vượt quyền lọt qua bộ test tấn công |
| Hỏi đáp | Execution accuracy trên tập khoá; biết từ chối câu ngoài phạm vi |
| Hiệu năng | 10 truy vấn chuẩn, p95 dưới 3 giây ở quy mô M |
| Khôi phục | RPO ≤24 giờ, RTO ≤2 giờ, diễn tập mỗi quý |

Quy mô dữ liệu: **S** khoảng 10 triệu dòng, **M** 100 triệu, **L** 500 triệu hoặc mức máy chịu được. Sinh thêm từ OULAD bằng bộ sinh có seed; công bố rõ là dữ liệu tổng hợp.

## 3. Lộ trình 52 tuần

### Quý 1: Nền móng (tuần 1–13)

| Tuần | Xây | Nghiệm thu | Đào sâu |
|---|---|---|---|
| 1 | Phỏng vấn giả định 5 vai trò, 20 câu hỏi nghiệp vụ, từ điển | Mỗi câu có người dùng và định nghĩa | Data product |
| 2 | Khảo sát OULAD, giấy phép, profiling | Báo cáo chất lượng nguồn | Grain, khoá, cardinality |
| 3 | Bộ sinh CRM, LMS, tài chính có lỗi và đáp án | Cùng seed ra cùng checksum | Dữ liệu tổng hợp |
| 4 | Parquet lab: encoding, row group, sort, nén | Báo cáo byte quét trước/sau | Columnar, predicate pushdown |
| 5 | Tự viết bảng mini có transaction log | Reader không thấy dữ liệu dở dang | ACID, optimistic concurrency |
| 6 | So Delta và Iceberg trên 8 tiêu chí | ADR-001 có số đo | Snapshot, manifest |
| 7 | MinIO, catalog, quy ước đặt tên, môi trường dev/test | Dựng lại bằng một lệnh | Compute/storage tách rời |
| 8 | Bronze batch: batch_id, checksum, idempotent | Chạy lại 3 lần không trùng | Exactly-once thực tế |
| 9 | Late data, file lỗi, quarantine, replay | 10 lỗi nạp xử lý đúng | Dead letter |
| 10 | Silver: chuẩn hoá, dedup, múi giờ | Bộ test dữ liệu xanh | Event time và processing time |
| 11 | SCD1/SCD2, as-of join | Tái tạo hồ sơ ở một ngày quá khứ | Temporal modeling |
| 12 | Gold star schema, 20 câu hỏi | Đối soát với nguồn | Kimball, Data Vault |
| 13 | Đo mốc, sửa SLO, bản phát hành v0.1 | Demo và tự phỏng vấn | Viết postmortem đầu tiên |

**Cổng Q1:** vẽ được đường đi của một dòng từ nguồn tới Gold, và giải thích vì sao chạy lại không sai.

### Quý 2: Độ tin cậy (tuần 14–26)

| Tuần | Xây | Nghiệm thu | Đào sâu |
|---|---|---|---|
| 14 | Tự viết bộ điều phối DAG tối giản | Retry, phụ thuộc, trạng thái | Scheduler |
| 15 | Chuyển sang Dagster, ADR so Airflow | Asset, partition, sensor | Data asset |
| 16 | Backfill, concurrency, resource limit | Backfill 12 tháng không hỏng bảng đang dùng | Backfill an toàn |
| 17 | dbt chuẩn hoá: macro, snapshot, CI chọn lọc | Chỉ build phần bị ảnh hưởng | State comparison |
| 18 | Quality rules 6 chiều | Danh mục 25 lỗi chèn | DQ là hợp đồng |
| 19 | Phát hiện bất thường theo mùa | Precision/recall so với luật tĩnh | Alert fatigue |
| 20 | Data contract có phiên bản | Thay đổi phá vỡ bị chặn ở CI | Compatibility |
| 21 | Tự viết đối sánh: blocking, scoring | Có mốc so sánh | Fellegi–Sunter |
| 22 | Splink, chọn ngưỡng, hàng chờ duyệt | Đạt mục tiêu precision | Golden record, unmerge |
| 23 | Column lineage từ SQL AST | Precision/recall cạnh trên 100 query | Parser, scope |
| 24 | OpenLineage sự kiện chạy | Nối code với lần chạy thật | Design và runtime lineage |
| 25 | Impact analysis trong PR | Bot liệt kê bảng bị ảnh hưởng | Blast radius |
| 26 | Ngày sự cố: 8 kịch bản, v0.2 | Đo MTTD/MTTR | Runbook |

**Cổng Q2:** người khác chèn một lỗi; bạn tìm ra nguyên nhân chỉ bằng công cụ của hệ thống.

### Quý 3: Streaming, quản trị, truy vấn (tuần 27–39)

| Tuần | Xây | Nghiệm thu | Đào sâu |
|---|---|---|---|
| 27 | Postgres nguồn, đọc WAL, replication slot | Giải thích được từng sự kiện | CDC |
| 28 | Debezium + Redpanda một node | Insert/update/delete đúng thứ tự khoá | Partition, offset |
| 29 | Consumer tự viết, upsert Delta | Kill bất kỳ lúc nào không mất/trùng | Delivery semantics |
| 30 | Out-of-order, watermark, schema evolution | Bộ test sự kiện trễ | Streaming correctness |
| 31 | Compaction, vacuum, clustering | Đo small files trước/sau | Table maintenance |
| 32 | Query lab: EXPLAIN, join, spill | 10 query có phân tích | Vectorized execution |
| 33 | So DuckDB, Trino hoặc Spark ở quy mô M | ADR; máy yếu thì thuê theo giờ | Distributed shuffle |
| 34 | Semantic layer: metric, dimension, join path | Một metric cho cùng số ở 3 nơi | Fan-out trap |
| 35 | Danh tính, RBAC, ABAC | Ma trận quyền có test | PDP/PEP |
| 36 | RLS/CLS qua AST, che PII | 100 test vượt quyền | Suy luận từ tổng hợp |
| 37 | Audit chỉ ghi thêm, lưu giữ, quyền xoá | Xoá một người khỏi snapshot cũ | Time travel và quyền riêng tư |
| 38 | Cổng SQL: cú pháp, quyền, chi phí, timeout | Property-based test | Defense in depth |
| 39 | Threat model, tự pentest, v0.3 | Không còn lỗi nghiêm trọng mở | STRIDE |

**Cổng Q3:** kill consumer và engine trong lúc ghi, rồi chứng minh dữ liệu vẫn đúng và không ai vượt quyền.

### Quý 4: AI, vận hành, trưởng thành (tuần 40–52)

| Tuần | Xây | Nghiệm thu | Đào sâu |
|---|---|---|---|
| 40 | Bộ 200 câu: dev/valid/khoá, có câu mơ hồ và ngoài phạm vi | Rà soát trùng lặp | Đánh giá NL2SQL |
| 41 | Mốc: template, LLM trực tiếp, LLM + semantic layer | Bảng so sánh kèm khoảng tin cậy | Ablation |
| 42 | Agent: hỏi lại, lập kế hoạch, sửa lỗi có giới hạn | Số khớp 100% kết quả query | Agent bounded |
| 43 | Giải thích biến động chỉ số | Phân rã cộng đúng tổng | Contribution analysis |
| 44 | Prompt injection qua dữ liệu và metadata | Không lộ hàng/cột bị cấm | Confused deputy |
| 45 | UI: catalog, lineage, quality | Test với 3 người dùng thử | UX dữ liệu |
| 46 | UI: hỏi đáp, 360°, audit | 5 vai trò đúng quyền | Accessibility |
| 47 | Observability: freshness, volume, cost, SLO | Cảnh báo theo error budget | SLI/SLO |
| 48 | Backup, restore, nâng cấp, rollback | Diễn tập đạt RPO/RTO | DR |
| 49 | Tải S/M/L, chi phí mỗi truy vấn | Biểu đồ điểm gãy | Capacity planning |
| 50 | IaC, triển khai cloud có trần chi phí và ngày huỷ | Dựng mới từ đầu ≤1 giờ | IaC |
| 51 | Tài liệu, case study, video | Người lạ chạy được | Technical writing |
| 52 | v1.0, đánh giá độc lập, roadmap | Phỏng vấn thử 60 phút | Retrospective |

**Cổng Q4:** người ngoài dựng hệ thống, chạy lại đánh giá và ra kết quả trong biên đã công bố.

## 4. Kiểm thử

| Tầng | Nội dung |
|---|---|
| Unit | Parser, quyền, merge, metric |
| Property-based | Idempotent; viết lại SQL không bao giờ nới quyền |
| Integration | MinIO, catalog, Dagster, CDC |
| Dữ liệu | Schema, khoá, đối soát, phân bố |
| Chaos | Kill giữa commit, hết đĩa, trễ, file hỏng, đổi schema |
| Bảo mật | CTE, UNION, subquery, read_parquet, ATTACH, COPY, suy luận nhóm nhỏ |
| AI | Tập khoá chỉ chạy ở bản phát hành, lưu mọi lần chạy |

## 5. Phòng thí nghiệm sự cố
1. Nạp trùng một batch. 2. Nguồn đổi đơn vị. 3. Hai writer cùng commit. 4. Consumer chết sau ghi, trước commit offset. 5. WAL đầy do slot treo. 6. Vacuum xoá file reader còn dùng. 7. Gộp nhầm hai sinh viên. 8. Metric đổi nghĩa âm thầm. 9. Quyền cũ còn trong cache. 10. Mất catalog, còn object store.

Mỗi bài: giả thuyết, cách tạo, phát hiện, khôi phục, postmortem, test chống tái diễn.

## 6. Rủi ro và điểm dừng

| Rủi ro | Xử lý |
|---|---|
| Máy 15GB RAM, GPU 4GB | Bật service theo profile; quy mô L hoặc Spark/Trino thì thuê theo giờ |
| Sa đà công cụ | Mỗi quý tối đa 3 công cụ mới, phải có ADR |
| Đề ghi Fabric/Databricks | Hỏi mentor tuần 1; viết bảng ánh xạ khái niệm; một lab trên bản thử nếu có |
| Bộ sinh quá dễ | Nhờ người khác viết kịch bản lỗi; tập khoá |
| Mất động lực | Bản chạy được mỗi quý; trễ quá 3 tuần thì cắt phạm vi |

**Cắt theo thứ tự:** tuần 50 cloud → 43 → 33 → 24. Không cắt: 5, 8, 11, 29, 36, 38, 40, 48.
**Dừng/rẽ:** sau Q1 hoặc Q2 đã có sản phẩm trọn vẹn để đưa vào CV.

## 7. Câu hỏi phỏng vấn phải trả lời được
- Commit Delta nguyên tử nhờ đâu khi object store không có rename nguyên tử?
- Vì sao exactly-once từ đầu tới cuối khó, và hệ thống này thay bằng gì?
- Backfill cùng lúc với job hằng ngày thì tránh ghi đè ra sao?
- Làm sao xoá một người khi còn time travel?
- Vì sao viết lại SQL chưa đủ làm ranh giới bảo mật?
- Khi nào DuckDB không còn phù hợp?
