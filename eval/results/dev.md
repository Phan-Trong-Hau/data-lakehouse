# NL2SQL, tập dev (máy sinh)

Câu hỏi do tác giả viết; mô hình qwen3:4b-instruct q4 qua Ollama cục bộ. Đúng = cùng tập kết quả. KTC 95% bootstrap theo họ câu hỏi. Tải máy đầu phiên 4.2; thời gian chỉ tham khảo.

| Hệ | Lần chạy | Trả lời đúng | KTC | Hỏi lại đúng | Từ chối đúng | Trả lời bừa câu phải từ chối/hỏi lại | Lỗi | p50/p95 s | Gọi model TB |
|---|--:|--:|---|--:|--:|--:|--:|--:|--:|
| agent | 1 | 53/56 = 0.95 | 0.89–1.00 | 9/12 = 0.75 | 11/15 = 0.73 | 1/27 | 2 | 1.8/3.0 | 1.05 |

Trả lời đúng theo độ khó:

| Hệ | 1 | 2 | 3 | 4 | 5 |
|---|--:|--:|--:|--:|--:|
| agent | 7/8 | 11/12 | 14/14 | 7/8 | 14/14 |

Phân loại lỗi (mong → ra):

- agent: refuse→clarify: 4, answer→answer: 3, clarify→error (NO_PLAN): 2, clarify→answer: 1
