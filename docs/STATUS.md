# Trạng thái (cập nhật 2026-11-25)

Chỉ ghi "xong" khi đã chạy. Toàn bộ test: `uv run pytest -q` (2026-11-26: 629 passed với `make up`; `make itest` riêng cũng xanh).
Mọi thay đổi nằm ở working tree, **chưa commit, chưa gắn tag** v0.1/v0.2.

| Tuần | Trạng thái | Bằng chứng (file, lệnh) | Còn thiếu |
|--:|---|---|---|
| 1 | một phần | `docs/requirements.md`, `docs/glossary.md`, `queries/` | Phỏng vấn người thật CHƯA LÀM (`docs/interview-template.md`) |
| 2 | xong | `docs/data-card.md`; `uv run python -m labs.oulad.profile` | Làm bằng script, không phải notebook |
| 3 | xong | `generator/`; `pytest tests/test_ingest.py -k generator` | |
| 4 | xong | `labs/parquet/`; `uv run python -m labs.parquet.run` | "Lạnh" là fadvise, không drop_caches |
| 5 | xong | `labs/minidelta/`; `pytest tests/test_minidelta.py` | |
| 6 | xong | ADR-001; `uv run python -m labs.tableformat.run` | So hai thư viện Python, không Spark/Trino; đổi tên cột Delta chưa thử |
| 7 | xong | `compose.yaml`; xoá volume rồi `make up && make doctor` 13/13 | "Máy sạch" chỉ thử bằng xoá volume. dbt/Dagster chạy trên đĩa; trên MinIO mới chạy test nạp |
| 8 | xong | `lakehouse/ingest.py`, ADR-013; `pytest tests/test_ingest.py tests/test_lake.py` | Trạng thái SQLite mặc định; Postgres qua test tích hợp |
| 9 | xong | `docs/runbooks/ingest.md`; cùng test | |
| 10 | xong | `dbt/models/silver`; `pytest tests/test_dbt.py` | |
| 11 | xong | `lakehouse/scd.py`, macro `scd2`; `pytest tests/test_scd.py` | |
| 12 | xong | `dbt/models/gold`, ADR-005; `pytest tests/test_gold.py` (20/20 khớp oracle độc lập) | Grain activity không có "loại hoạt động" |
| 13 | một phần | `docs/BASELINE.md`; `uv run python -m labs.baseline.run 27500 S` | Tự phỏng vấn, demo, người khác theo README, tag v0.1: CHƯA LÀM. 99% ngày chưa đo |
| 14 | xong | `labs/scheduler/`; `make itest` (gồm timeout task treo) | |
| 15 | xong | `orchestration/`, ADR-004; `pytest tests/test_orchestration.py` | Không chạy Airflow; daemon/UI Dagster chưa chạy; sensor thử bằng test |
| 16 | xong | `lakehouse/backfill.py`; `pytest tests/test_backfill.py` (đĩa + MinIO, cả build toàn bộ trên MinIO) | |
| 17 | một phần | `tools/dbt_ci.py`; `pytest tests/test_dbt.py` | `.github/workflows/ci.yml` CHƯA CHẠY trên GitHub |
| 18 | một phần | `quality/results.md` (0,912, giữ nguyên), `quality/results_v2.md` (biến thể mới rút ngẫu nhiên, mở một lần: **0,907**) | Vẫn dưới 0,95. near_duplicate sửa cửa sổ 5 s→10 phút: 11/15 trên biến thể mới |
| 19 | xong | `quality/anomaly/results.md`; `uv run python -m quality.anomaly.evaluate score` | Precision theo mùa chỉ 0,33: chưa dùng để gọi người |
| 20 | xong | `lakehouse/contracts.py`; `pytest tests/test_contracts.py` (30/30) | Đổi nghĩa mà không khai `meaning` thì không bắt được |
| 21 | xong | `labs/linkage/results.md`; `uv run python -m labs.linkage.run score` | Ngưỡng ở biên lưới; dữ liệu dễ |
| 22 | một phần | `identity/`, golden record vào `dim_student` (`silver_golden`, test SQL = Python) | Recall thế giới khó 0,46; hàng chờ duyệt chưa có người/giao diện |
| 23 | xong | `lineage/results.md`; `uv run python -m lineage.evaluate` | 100 câu và parser cùng tác giả; SQL thật đã lộ một lỗ hổng (postmortem 5) |
| 24 | xong | `lineage/runtime.py`; sự kiện kiểm bằng JSON Schema chính thức OpenLineage 2-0-2 (`lineage/spec/`, `tests/test_lineage.py`) | Chưa gửi vào server lineage |
| 25 | một phần | `tools/impact/`; `uv run python -m tools.impact.evaluate` | Lần đầu 18/20 (precision 0,651), sửa UNION ALL rồi 20/20 trên cùng bộ. Bot PR CHƯA CHẠY |
| 26 | một phần | `incidents/`; `uv run python -m incidents.drill` | Người khác chèn lỗi, bấm giờ người: CHƯA LÀM. Tag v0.2 chưa gắn |
| Cổng Q1–Q4 | CHƯA QUA | `docs/gates.md` | Thi miệng, người khác chèn lỗi |
| 27 | xong | `labs/wal/results.md`; `uv run python -m labs.wal.run` (cần `make up`) | |
| 28 | xong | `compose.yaml` profile cdc, `cdc/application.properties`; `stream/results.md` | Debezium/Redpanda 1 nút |
| 29 | xong | `stream/consumer.py`; `pytest tests/test_stream.py` (100 crash giả); `make cdc-up && python -m stream.kill_lab 100`: 100 SIGKILL thật, khớp nguồn, 0 trùng | |
| 30 | xong | `stream/windows.py`, DLQ, cột mới; `tests/test_stream.py` | Đổi kiểu cột nguồn chỉ vào DLQ, chưa có quy trình nâng contract |
| 31 | xong | `jobs/`; `uv run python -m jobs.lab` | |
| 32 | xong | `labs/query/results.md` (đoán đúng 7/10), hash join có spill `tests/test_q3_labs.py` | |
| 33 | một phần | `labs/engines/results.md` (DuckDB vs DataFusion), ADR-003 | Trino/Spark, quy mô M: **NOT RUN** (RAM, không thuê máy); không có giá mỗi query |
| 34 | xong | `semantic/`, ADR-009; `pytest tests/test_semantic.py` (55 truy vấn + 3 nơi) | |
| 35 | xong | `authz/`; `tests/test_access.py` (ma trận, thu hồi, fail closed) | Không SSO/MFA |
| 36 | xong | `gateway/service.py`; 103 ca tấn công + fuzz 10.000; `gate.py` không đổi | Trừ hai tổng và kênh thời gian: rủi ro còn lại, đã ghi |
| 37 | xong | `privacy/erase.py`, `docs/PRIVACY.md`, ADR-010; `pytest tests/test_privacy.py` (quét byte cả log Delta cũ: 0) | Chỉ trên đĩa cục bộ, chưa trên MinIO có versioning; nguồn/Kafka/WAL ngoài phạm vi |
| 38 | xong | `labs/estimate.md`; trần byte/tích dòng/timeout; fuzz 10.000 | Ước lượng lần đầu thấp hơn thật 59/61, đã sửa; vẫn dư cho vai có lọc hàng |
| 39 | một phần | `docs/THREAT_MODEL.md`, `security/results.md` (36/36), diễn tập xoay khoá MinIO + token | Không có người kiểm độc lập; tag v0.3 chưa gắn |
| 40 | xong | `eval/questions/` 200 câu **tác giả tự viết**, chia theo họ câu, khoá bằng SHA-256 | Rà soát lượt 2 chỉ bằng máy (độ trùng từ), không có người thứ hai |
| 41 | xong | `eval/results/valid.md` (3 lần), `dev.md` | Tinh chỉnh prompt trên dev (từ 0,52 lên 0,95) |
| 42 | xong | `agent/`; `tests/test_agent.py`; tập khoá mở **một lần**: agent 48/56 = 0,86 (KTC 0,73–0,96), hỏi lại 9/9, từ chối 13/14 | |
| 43 | xong | `agent/explain.py`; test cộng đúng tổng, Simpson | |
| 44 | xong | `eval/security/results.md` (0/15 lộ, 0/10 từ chối nhầm); 24 kế hoạch độc × 2 vai trong test | Chỉ 15+10 câu, tác giả viết |
| 45 | một phần | `ui/`, `/v1/catalog`, `/v1/quality`, `/v1/lineage` | Thử 3 người: CHƯA LÀM (`docs/ui-usability.md`); chưa chạy trong trình duyệt thật |
| 46 | một phần | `/v1/ask`, `/v1/student`, `/v1/audit`; `tests/test_api.py` 7 vai qua HTTP; tương phản kiểm bằng test | Trình đọc màn hình, trình duyệt: chưa |
| 47 | xong | `observability/`, `docs/runbooks/oncall.md`; 6 sự cố tới đúng kênh giả lập (`tests/test_ops.py`) | Kênh là file, chưa chạy liên tục |
| 48 | xong | `backup/`, `docs/runbooks/dr.md`, `backup/results.md` (RTO máy 15 s ở demo, 20 câu giống hệt) | Lịch tự động, bản sao ngoài máy, người bấm giờ: chưa |
| 49 | một phần | `labs/capacity/results.md` | Gold phóng tới 2,2 triệu dòng; ETL M/L: NOT RUN; giá tiền: không có (chỉ CPU s/1.000 truy vấn) |
| 50 | không làm (cloud) | Diễn tập dựng từ bản sao sạch cục bộ: `uv sync` offline + `make demo` 54 s | Cloud/IaC: NOT RUN theo quy định (không cloud, không tài khoản) |
| 51 | một phần | `README.md`, `docs/case-study.md` | Video, người lạ cài: CHƯA LÀM |
| 52 | chưa | Tập khoá đã chạy | Người ngoài tái lập, phỏng vấn 60 phút, tag v1.0: CHƯA LÀM |

## Lỗi và giới hạn đã biết
- RSS 3,8 GB khi nạp S; quy mô M/L chưa thử.
- `write_deltalake` nhiều bảng không nguyên tử giữa các bảng (chỉ trong một bảng).
- Xoá `warehouse.duckdb` phải chạy lại `identity.pipeline` để áp lại sổ gộp.
- `deltalake` cảnh báo `to_pyarrow_table` (engine pyarrow) sẽ bị bỏ.
- Dagster có biến môi trường `TEST_HOLD_PARTITION` phục vụ test kill.
- Dữ liệu cá nhân (bịa) nằm rõ trong Bronze/Silver cục bộ; phân quyền theo cột là Q3.
