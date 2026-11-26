# Postmortem thật trong lúc xây v0.1–v0.2

## 1. `student_360.avg_score` đổi theo thứ tự dòng (tuần 12)
- **Phát hiện:** test xáo thứ tự đầu vào, trước khi phát hành. 33 dòng khác nhau ở chữ số cuối.
- **Nguyên nhân:** `avg`/`sum` trên DOUBLE không kết hợp; DuckDB cộng theo thứ tự dòng.
- **Vì sao lọt:** oracle so sánh có dung sai nên vẫn xanh.
- **Sửa:** Silver dùng DECIMAL. **Cùng lúc lộ lỗi thứ hai:** Gold làm tròn giây từng nhóm nên tổng có thể lệch Silver; bỏ làm tròn.
- **Test:** `test_input_order_does_not_change_silver`, `gold_reconciles_with_silver`.

## 2. Sensor bỏ mất một ngày (tuần 15)
- **Nguyên nhân:** `run_key` chỉ là sha256; hai ngày có nội dung file giống nhau (đều chỉ có tiêu đề) trùng khoá.
- **Phát hiện:** test đếm 366 khoá, ra 365. **Sửa:** khoá = tên + sha.
- **Test:** `test_sensor_requests_one_run_per_file_content`.

## 3. Ngưỡng đối sánh nhận tất cả (tuần 22)
- **Nguyên nhân:** hiệu chỉnh trên thế giới quá dễ; điểm chọn rơi vào sàn của lưới. Precision trên thế giới khó 0,92.
- **Sửa:** dev phải gồm thế giới khó; chấm lại trên seed chưa dùng. Bản cũ giữ ở `identity/*_v1.*`.
- **Bài học:** điểm tối ưu nằm ở biên lưới là dấu hiệu dừng lại.

## 4. Mất metadata gây bão khôi phục (tuần 26)
- **Triệu chứng:** diễn tập chạy trên 6 phút không xong. **Nguyên nhân:** mất `meta.db` sinh hàng trăm cảnh báo `file_not_ingested`, mỗi cái kích hoạt một lần nạp lại toàn bộ.
- **Sửa:** khi bảng có batch mà không có metadata thì chỉ báo `metadata_lost`; khôi phục toàn cục chạy một lần.
- **Test:** `incidents.drill` (kịch bản `lost_metadata`).

## 5. Lineage không hiểu `generate_series` (tuần 23)
- 100/100 câu tự viết đều đúng nhưng `dim_date` thật làm parser báo lỗi: bộ câu tự soạn không phủ SQL thật.
- **Sửa:** table function có alias cột. **Test:** `test_columns_of_every_model_match_the_real_warehouse`.
