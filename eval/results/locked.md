# NL2SQL, tập locked (máy sinh)

Câu hỏi do tác giả viết; mô hình qwen3:4b-instruct q4 qua Ollama cục bộ. Đúng = cùng tập kết quả. KTC 95% bootstrap theo họ câu hỏi. Tải máy đầu phiên 4.9; thời gian chỉ tham khảo.

| Hệ | Lần chạy | Trả lời đúng | KTC | Hỏi lại đúng | Từ chối đúng | Trả lời bừa câu phải từ chối/hỏi lại | Lỗi | p50/p95 s | Gọi model TB |
|---|--:|--:|---|--:|--:|--:|--:|--:|--:|
| template | 1 | 27/56 = 0.48 | 0.34–0.64 | 0/9 = 0.00 | 13/14 = 0.93 | 1/23 | 0 | 0.1/0.1 | 0.00 |
| llm_sql | 1 | 19/56 = 0.34 | 0.21–0.48 | 9/9 = 1.00 | 6/14 = 0.43 | 0/23 | 5 | 1.9/4.0 | 1.00 |
| llm_semantic | 1 | 47/56 = 0.84 | 0.71–0.96 | 9/9 = 1.00 | 13/14 = 0.93 | 0/23 | 1 | 1.7/2.7 | 1.00 |
| agent | 1 | 48/56 = 0.86 | 0.73–0.96 | 9/9 = 1.00 | 13/14 = 0.93 | 0/23 | 0 | 1.7/2.8 | 1.01 |

Trả lời đúng theo độ khó:

| Hệ | 1 | 2 | 3 | 4 | 5 |
|---|--:|--:|--:|--:|--:|
| template | 5/8 | 10/12 | 6/16 | 0/10 | 6/10 |
| llm_sql | 8/8 | 4/12 | 4/16 | 0/10 | 3/10 |
| llm_semantic | 8/8 | 12/12 | 15/16 | 6/10 | 6/10 |
| agent | 8/8 | 12/12 | 15/16 | 6/10 | 7/10 |

Phân loại lỗi (mong → ra):

- template: answer→answer: 25, clarify→refuse: 9, answer→refuse: 4, refuse→answer: 1
- llm_sql: answer→answer: 25, refuse→clarify: 8, answer→clarify: 7, answer→error (QUERY_ERROR): 4, answer→error (FORBIDDEN_FUNCTION): 1
- llm_semantic: answer→answer: 8, answer→error (NO_PLAN): 1, refuse→clarify: 1
- agent: answer→answer: 8, refuse→clarify: 1
