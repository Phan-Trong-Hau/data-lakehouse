# ADR-009: Semantic layer tự viết

YAML + trình biên dịch nhỏ thay vì MetricFlow/Cube: cần biên dịch ra SQL đi **qua cổng**, và cần từ chối thay vì đoán. Mỗi fact gộp riêng rồi nối theo chiều nên không fan-out; tỷ lệ chia sau khi gộp; fact bán cộng buộc chọn một ngày.

Kiểm: 55 truy vấn khớp pandas viết độc lập; 3 metric khớp ở ba nơi (biên dịch, SQL tay, oracle từ CSV). **Giới hạn:** nhiều chiều cùng bảng ngày, không có cửa sổ thời gian hay so cùng kỳ. **Đổi ý khi** cần trên khoảng 50 metric.
