# Sai số ước lượng byte (máy sinh)

61 truy vấn (tập dev và 5 câu SQL). Ước lượng / byte thật nạp vào engine: min 0.98, p50 1.28, p95 2.51, max 2.69. Ước lượng thấp hơn thật: 7/61.

Bản đầu: p50 0,44, thấp hơn thật 59/61, vì cổng nạp mọi cột được phép còn ước lượng chỉ tính cột dùng. Đã sửa: chỉ nạp cột được nhắc tên. Bộ lọc hàng (giảng viên, cố vấn) không được tính nên ước lượng cho họ dư.
