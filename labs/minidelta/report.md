# Bảng mini có transaction log

Cài đặt: `table.py`. Kiểm: `uv run pytest tests/test_minidelta.py -q`.

- Commit là tạo file log theo kiểu "tạo nếu chưa có". Trên đĩa dùng `link()`; `rename()` **ghi đè**
  đối thủ nên không dùng được. Trên S3 không có rename nguyên tử; dùng
  `If-None-Match: *`: 16 luồng tranh một khoá trên MinIO, đúng một luồng thắng (test tích hợp).
- `append` được rebase; `overwrite` từ chối khi bảng đã đổi; xoá file đã bị xoá thì `Conflict`.
- Kill thật bằng `SIGKILL` ở 4 điểm (trước ghi dữ liệu, sau ghi dữ liệu, trước commit, sau
  commit). Trước commit: bảng y nguyên, chỉ còn file mồ côi. Sau commit: dữ liệu đã bền.
- 1.000 lượt ghi xen kẽ từ 4 tiến trình, reader đọc liên tục: không thấy lô dở dang.

Giới hạn: không có checkpoint (đọc log là O(số commit)), không có schema, không vacuum tự động.
