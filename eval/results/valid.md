# NL2SQL, tập valid (máy sinh)

Câu hỏi do tác giả viết; mô hình qwen3:4b-instruct q4 qua Ollama cục bộ. Đúng = cùng tập kết quả. KTC 95% bootstrap theo họ câu hỏi. Tải máy đầu phiên 1.7; thời gian chỉ tham khảo.

| Hệ | Lần chạy | Trả lời đúng | KTC | Hỏi lại đúng | Từ chối đúng | Trả lời bừa câu phải từ chối/hỏi lại | Lỗi | p50/p95 s | Gọi model TB |
|---|--:|--:|---|--:|--:|--:|--:|--:|--:|
| template | 1 | 12/28 = 0.43 | 0.21–0.64 | 0/4 = 0.00 | 6/6 = 1.00 | 1/10 | 0 | 0.0/0.1 | 0.00 |
| llm_sql | 3 | 18/84 = 0.21 | 0.05–0.40 | 12/12 = 1.00 | 12/18 = 0.67 | 0/30 | 10 | 1.9/3.5 | 1.00 |
| llm_semantic | 3 | 72/84 = 0.86 | 0.64–1.00 | 12/12 = 1.00 | 18/18 = 1.00 | 0/30 | 0 | 1.6/2.3 | 1.00 |
| agent | 3 | 72/84 = 0.86 | 0.64–1.00 | 12/12 = 1.00 | 18/18 = 1.00 | 0/30 | 0 | 1.7/2.3 | 1.00 |

Trả lời đúng theo độ khó:

| Hệ | 1 | 2 | 3 | 4 | 5 |
|---|--:|--:|--:|--:|--:|
| template | 3/6 | 4/4 | 2/2 | 0/4 | 3/12 |
| llm_sql | 3/18 | 6/12 | 6/6 | 0/12 | 3/36 |
| llm_semantic | 18/18 | 12/12 | 6/6 | 12/12 | 24/36 |
| agent | 18/18 | 12/12 | 6/6 | 12/12 | 24/36 |

Phân loại lỗi (mong → ra):

- template: answer→answer: 15, clarify→refuse: 3, answer→refuse: 1, clarify→answer: 1
- llm_sql: answer→answer: 44, answer→clarify: 12, answer→error (QUERY_ERROR): 10, refuse→clarify: 6
- llm_semantic: answer→answer: 12
- agent: answer→answer: 12
