# ADR-007: Đối sánh người

Bản tự viết (`labs/linkage`) để hiểu m/u và blocking; Splink 5 (`identity/`) để vận hành, vì đã có
EM, u-sampling, giải thích trọng số.

Số đo giữ riêng ở `labs/linkage/results.md`, `identity/results.md`.

**Kết quả âm đáng giữ:** hiệu chỉnh lần 1 chỉ trên thế giới dễ chọn ngưỡng 0,005 — sàn của lưới, nhận
mọi cặp; trên thế giới khó precision còn 0,92 (`results_v1.md`). Lần 2 bắt cả thế giới khó phải đạt
0,99 trên dev rồi chấm ở seed chưa dùng: precision giữ được nhưng recall thế giới khó chỉ ~0,46. Tức
là thiếu trường thì **phải có người duyệt**, không có ngưỡng nào cứu được.

Ngưỡng của bản tự viết (−4 bit) cũng nằm ở biên lưới và không dùng cho vận hành.

**Ràng buộc** mỗi nguồn tối đa một mã trong một người: đúng với bộ sinh, **không chắc** đúng ngoài đời
(nguồn thật có tài khoản trùng).

**Gộp hoàn tác được:** sổ chỉ ghi thêm; tách tạo "cấm nối" nên lần chạy sau không gộp lại.
**Đổi ý khi** có nhãn thật để hiệu chỉnh.
