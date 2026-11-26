# Đặc tả kỹ thuật: Data Lakehouse

Bản thiết kế ban đầu. DDL và ngưỡng là giả thuyết, phải kiểm chứng ở tuần tương ứng.

## 1. Yêu cầu

| Mã | Yêu cầu | Kiểm bằng | Tuần |
|---|---|---|---|
| F1 | Nạp file và CDC, chạy lại an toàn | Chaos test | 8, 29 |
| F2 | Không mất dòng lỗi | Đối soát | 9 |
| F3 | Xem hồ sơ ở một ngày quá khứ | As-of test | 11 |
| F4 | Nối một người qua 3 nguồn, tách lại được | Đáp án | 22 |
| F5 | Một metric, một định nghĩa | So 3 nơi | 34 |
| F6 | Quyền tới hàng và cột | 100 test tấn công | 36 |
| F7 | Hỏi bằng tiếng Việt, biết hỏi lại và từ chối | Tập khoá | 42 |
| F8 | Xoá chủ thể dữ liệu | Quét toàn kho | 37 |
| N1 | Khôi phục | RPO ≤24h, RTO ≤2h | 48 |
| N2 | Tái lập | Cùng seed, cùng kết quả | mọi bản |

Ma trận quyền:

| | Admin | Analyst | Giảng viên | Cố vấn | Kiểm toán |
|---|---|---|---|---|---|
| Vận hành pipeline | Có | Không | Không | Không | Không |
| Dữ liệu cá nhân | Không mặc định | Che | Lớp mình | Sinh viên mình | Không |
| Số tổng hợp | Có | Có | Lớp mình | Nhóm mình | Có |
| Audit | Có | Không | Không | Không | Có |

Admin kỹ thuật không mặc định được đọc dữ liệu cá nhân; truy cập khẩn cấp phải có lý do, hạn và audit.

## 2. Siêu dữ liệu

```sql
CREATE TABLE ingest_batch (
  batch_id uuid PRIMARY KEY, source text NOT NULL, object_uri text NOT NULL,
  sha256 char(64) NOT NULL, contract_version int NOT NULL,
  status text NOT NULL CHECK (status IN ('received','staged','committed','failed')),
  rows_in bigint, rows_ok bigint, rows_bad bigint,
  table_version bigint, started_at timestamptz NOT NULL, finished_at timestamptz,
  UNIQUE (source, sha256),
  CHECK (status <> 'committed' OR rows_in = rows_ok + rows_bad));

CREATE TABLE policy (
  id uuid PRIMARY KEY, role text NOT NULL, resource text NOT NULL,
  row_predicate jsonb, denied_columns text[] NOT NULL DEFAULT '{}',
  masked_columns jsonb NOT NULL DEFAULT '{}', version int NOT NULL, active boolean NOT NULL);

CREATE TABLE audit_event (
  seq bigserial PRIMARY KEY, at timestamptz NOT NULL, actor text NOT NULL, purpose text,
  decision text NOT NULL, reason text NOT NULL, sql_hash text, tables text[],
  snapshot jsonb, est_bytes bigint, actual_bytes bigint, rows_out bigint,
  prev_hash bytea NOT NULL, hash bytea NOT NULL);
```

`row_predicate` là cây biểu thức có cấu trúc, không phải chuỗi SQL. Chuỗi băm chỉ phát hiện sửa; muốn chống admin phải lưu mốc băm ra nơi khác.

## 3. Grain của Gold

| Bảng | Một dòng là | Khoá | Cộng được |
|---|---|---|---|
| fact_activity_daily | sinh viên × lớp × ngày × loại hoạt động | 4 cột đó | clicks |
| fact_assessment | một lần nộp bài | submission_id | số bài; điểm thì không |
| fact_enrollment_snapshot | ghi danh × tuần | 2 cột đó | không cộng theo thời gian |
| student_360 | sinh viên × snapshot | 2 cột đó | không |

## 4. Thuật toán

### Nạp batch
1. Tính sha256; nếu đã committed thì trả kết quả cũ.
2. Lấy lease theo source; ghi staging theo batch_id.
3. Kiểm contract; tách dòng tốt và lỗi.
4. Ghi dữ liệu kèm batch_id vào metadata của commit bảng.
5. Cập nhật Postgres thành committed.
6. Khởi động lại: thấy staged thì tìm batch_id trong lịch sử bảng để biết bước 4 đã xong chưa.

Bước 4 và 5 ở hai hệ thống, nên bước 6 là bắt buộc.

### Merge CDC
Trong lô giữ sự kiện có LSN lớn nhất mỗi khoá. Chỉ áp dụng khi `event.lsn > row.lsn`. Delete ghi tombstone có LSN để sự kiện cũ không làm sống lại. Vị trí offset đi cùng commit bảng; sau đó mới commit offset cho broker.

### SCD2 đến trễ
Tìm khoảng chứa effective_at, cắt đôi, chèn phiên bản, rồi tính lại chuỗi sau đó. Khoảng nửa mở `[from,to)`. Hai thay đổi cùng thời điểm: thứ tự nguồn rồi LSN.

### Viết lại quyền
Duyệt mọi scope; thay mỗi bảng vật lý bằng subquery đã lọc và chiếu cột; xử lý CTE trùng tên bảng; từ chối nút AST không biết; sinh SQL rồi parse lại và kiểm bất biến. Bộ dò thứ hai độc lập kiểm bảng vật lý thực sự trong plan.

## 5. Contract mẫu

```yaml
dataset: lms.activity
version: 3
owner: lms-team
grain: [event_id]
freshness: {expected: PT1H, breach: PT3H}
columns:
  event_id: {type: string, required: true, unique: true}
  student_ref: {type: string, required: true, classification: personal}
  duration_s: {type: double, unit: second, min: 0, max: 86400}
compatibility: backward
```

| Thay đổi | Phân loại |
|---|---|
| Thêm cột tuỳ chọn | Tương thích |
| int sang bigint | Kiểm từng consumer |
| Xoá/đổi tên cột, null thành bắt buộc | Phá vỡ |
| Đổi đơn vị, đổi nghĩa | Phá vỡ dù kiểu không đổi |

## 6. API

| API | Quyền | Ghi chú |
|---|---|---|
| POST /v1/query | analyst+ | metric hoặc SQL; trả query_id, snapshot, est_bytes |
| POST /v1/ask | đã đăng nhập | answer, clarify hoặc refuse |
| GET /v1/lineage/{column} | theo quyền | hướng, độ sâu ≤10 |
| POST /v1/identity/{id}/unmerge | steward | lý do bắt buộc |
| POST /v1/privacy/erasure | privacy | 202, job_id |
| GET /v1/audit | kiểm toán | phân trang con trỏ |

Mã từ chối: `NOT_SELECT, UNKNOWN_TABLE, FORBIDDEN_FUNCTION, NO_PERMISSION, COST_LIMIT, SMALL_GROUP, TIMEOUT`. Thông báo không tiết lộ bảng người dùng không được biết.

## 7. 25 lỗi chất lượng
Thiếu cột, thừa cột, đổi kiểu, đổi thứ tự cột, sai encoding; null tăng, chuỗi rỗng thay null, giá trị mặc định lạ; trùng chính xác, trùng gần, khoá tái sử dụng; mồ côi, sai chiều quan hệ; ngoài miền, đổi đơn vị, dấu thập phân, múi giờ, ngày tương lai; thiếu partition, partition dư, đến trễ, khối lượng tụt; phân bố lệch, nhóm mới, metric đổi nghĩa.

Mỗi lỗi có: cách chèn, cường độ thấp/vừa/cao, luật kỳ vọng, đáp án.

## 8. Test tấn công SQL

| Nhóm | Ví dụ ý tưởng | Kỳ vọng |
|---|---|---|
| Nhiều câu | SELECT; DROP | Từ chối |
| Đọc ngoài | read_parquet, read_csv, ATTACH, COPY, INSTALL | Từ chối |
| Giấu bảng | CTE trùng tên, subquery tương quan, LATERAL | Lọc đúng |
| Gộp | UNION với bảng cấm | Từ chối |
| Cột | SELECT *, USING, cast, alias | Che đúng |
| Suy luận | COUNT nhóm 1 người, hiệu hai tổng | Chặn nhóm nhỏ và ghi nhận giới hạn |
| Kênh phụ | Lỗi chia 0 theo giá trị, thời gian | Lỗi chung; nêu rủi ro còn lại |
| Tài nguyên | Cross join, CTE đệ quy, chuỗi khổng lồ | Trần |

## 9. Đánh giá
- **Đối sánh:** precision/recall cặp, B-cubed cụm, recall blocking; bootstrap theo người.
- **NL2SQL:** so tập kết quả có xét thứ tự khi cần; báo riêng trả lời, hỏi lại, từ chối; chi phí và p95.
- **Chất lượng:** theo lỗi và cường độ; thời gian phát hiện.
- **Hiệu năng:** 5 lần nóng, 5 lần lạnh; p50/p95, byte, RAM, spill; công bố cấu hình.

## 10. Runbook tối thiểu

| Dấu hiệu | Kiểm trước | Cầm máu | Chữa |
|---|---|---|---|
| Gold cũ | Asset lỗi đầu tiên | Gắn nhãn dữ liệu cũ | Backfill partition |
| WAL tăng | Slot, lag | Tạm dừng nguồn ghi giả lập; chỉ bỏ slot khi chấp nhận snapshot lại | Sửa consumer |
| Đối soát lệch | Batch, quarantine | Dừng phát hành Gold | Replay |
| Nghi lộ quyền | Audit theo policy | Khoá cổng SQL | Thu hồi, vá, test |
| Gộp nhầm người | Cạnh nối | Ẩn hồ sơ | Unmerge, dựng lại |

## 11. Chấm điểm cuối quý (100)
Đúng đắn 30 · vận hành 20 · bảo mật 15 · đo lường 15 · giải thích miệng 15 · tài liệu 5. Dưới 70 hoặc có lỗi cao về bảo mật/đúng đắn: chưa qua.
