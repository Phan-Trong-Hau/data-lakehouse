# ADR-002: MinIO bản Chainguard + Postgres làm catalog

**Bối cảnh.** Ngày 2026-11-25 Docker Hub và Quay **không còn phục vụ** `minio/minio` (manifest bị từ chối). 

**Phương án.** Bản Chainguard (còn vá), `bitnamilegacy` (đóng băng), SeaweedFS, hoặc chỉ đĩa cục bộ.

**Quyết định.** `cgr.dev/chainguard/minio` ghim digest, trần 512 MB (đo lúc nghỉ 252 MB); Postgres 16 trần 256 MB (đo 19 MB). Mã chỉ dùng API S3 chuẩn (`If-None-Match`), đổi nhà cung cấp không phải sửa. Chế độ mặc định khi phát triển là đĩa cục bộ + SQLite; MinIO/Postgres chạy qua test tích hợp.

**An toàn.** Ứng dụng dùng tài khoản `lake-app` chỉ đọc/ghi `lake/dev/*`, `lake/test/*`; role `lake_app` không superuser. `make doctor` thử cả những việc **phải bị từ chối**.

**Giới hạn.** Bản ghim là tag `latest` của ngày tải; không có kênh cập nhật tự động. **Đổi ý khi** bản này ngừng.
