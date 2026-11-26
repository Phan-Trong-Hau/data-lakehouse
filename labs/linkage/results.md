# Đối sánh tự viết (máy sinh)

Ngưỡng đóng băng -4 bit; thế giới giữ riêng seed (101, 102, 103, 104, 105), 1.500 người mỗi thế giới.

| Đo | Giá trị | KTC 95% (bootstrap theo người) |
|---|--:|---|
| precision cặp (mẫu số gồm cả cặp bị blocking bỏ) | 0.9920 | 0.9903–0.9934 |
| recall cặp (mẫu số gồm cả cặp bị blocking bỏ) | 0.9935 | 0.9919–0.9949 |
| blocking_recall | 0.9860 | |
| bcubed_p | 0.9950 | |
| bcubed_r | 0.9957 | |
| precision, thế giới khó (xoá 40% ngày sinh/điện thoại/email) | 0.9160 | 0.9106–0.9216 |
| recall, thế giới khó (xoá 40% ngày sinh/điện thoại/email) | 0.8580 | 0.8508–0.8647 |
| blocking_recall, thế giới khó | 0.8919 | |
| cặp ứng viên TB | 37035 | |

Recall của từng luật blocking (thế giới 101):

| Luật | Recall | Cặp |
|---|--:|--:|
| email | 0.305 | 1,162 |
| phone | 0.217 | 928 |
| dob | 0.845 | 5,675 |
| name | 0.819 | 5,754 |
| dob_swapped | 0.058 | 1,200 |
| name_dob_year | 0.806 | 30,395 |
