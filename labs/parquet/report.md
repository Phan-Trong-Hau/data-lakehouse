# Parquet lab (tuần 4)

Số: [results.md](results.md) (`uv run python -m labs.parquet.run`, OULAD studentVle 10,66 triệu dòng, truy
vấn `sum(sum_click) WHERE date BETWEEN 100 AND 102`, 1 luồng, 5 lạnh + 5 nóng, mỗi lần một tiến trình).
Lạnh = `posix_fadvise(DONTNEED)`, không cần root; là gợi ý cho kernel nên cột "KB đọc đĩa"
(`/proc/self/io`) là bằng chứng. Cache của ổ NVMe không kiểm soát được.

- **Row group** 100k–1M tốt nhất (6–7 ms); 10k tệ nhất (25 ms): file bị bỏ gần hết nhưng phải đọc 876 KB
  footer/metadata; 5M phải đọc 4,3 MB vì chỉ bỏ được 2/3 nhóm.
- **Sort theo date**: bỏ 105/107 nhóm, đọc 224 KB thay vì 2.792 KB lạnh.
- **Nghịch lý**: file sort theo date **to hơn** (45,3 so với 29,4 MB snappy; 35,2 so với 23,4 zstd). Thứ tự gốc gom
  theo khoá học và trang nên RLE/từ điển nén tốt hơn. Sort để bỏ nhóm không miễn phí.
- **Dictionary** tắt: 75,1 MB so với 45,3. **zstd** nhỏ nhất, lạnh chậm hơn snappy 2,8 ms ở cỡ này.
- **Footer**: `skipped()` đọc min/max của `date` từng nhóm; nhóm bị bỏ khi khoảng không giao [100,102].
  Bản không sort vẫn bỏ được 64/107 vì trong một khoá dữ liệu đã tăng theo ngày.

Giới hạn: một truy vấn rất chọn lọc; chênh 1–3 ms nhỏ, đừng suy rộng. Tốn 2,3 GB RAM lúc ghi.
