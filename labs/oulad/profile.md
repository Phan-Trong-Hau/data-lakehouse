# Profiling OULAD (máy sinh, không sửa tay)

## Khoá ứng viên

| Bảng | Dòng | Cột ứng viên | Null/`?` | Dòng trùng khoá |
|---|--:|---|--:|--:|
| courses | 22 | code_module,code_presentation | 0 | 0 |
| assessments | 206 | id_assessment | 0 | 0 |
| vle | 6,364 | id_site | 0 | 0 |
| studentInfo | 32,593 | id_student | 0 | 3,808 |
| studentInfo | 32,593 | code_module,code_presentation,id_student | 0 | 0 |
| studentRegistration | 32,593 | id_student | 0 | 3,808 |
| studentRegistration | 32,593 | code_module,code_presentation,id_student | 0 | 0 |
| studentAssessment | 173,912 | id_student | 0 | 150,543 |
| studentAssessment | 173,912 | id_assessment,id_student | 0 | 0 |
| studentVle | 10,655,280 | code_module,code_presentation,id_student,id_site,date | 0 | 2,195,960 |

## Dòng mồ côi

| Con | Cha | Dòng con không có cha |
|---|---|--:|
| studentInfo | courses | 0 |
| studentRegistration | studentInfo | 0 |
| studentInfo | studentRegistration | 0 |
| studentAssessment | assessments | 0 |
| studentVle | studentInfo | 0 |
| studentVle | vle | 0 |
| assessments | courses | 0 |
| vle | courses | 0 |

## Cột

| Bảng | Cột | Phân biệt | `?` | Không phải số | Min | Max |
|---|---|--:|--:|--:|---|---|
| courses | code_module | ~7 | 0 | 22 | None | None |
| courses | code_presentation | ~4 | 0 | 22 | None | None |
| courses | module_presentation_length | ~7 | 0 | 0 | 234.0 | 269.0 |
| assessments | code_module | ~7 | 0 | 206 | None | None |
| assessments | code_presentation | ~4 | 0 | 206 | None | None |
| assessments | id_assessment | ~203 | 0 | 0 | 1752.0 | 40088.0 |
| assessments | assessment_type | ~3 | 0 | 206 | None | None |
| assessments | date | ~71 | 11 | 11 | 12.0 | 261.0 |
| assessments | weight | ~24 | 0 | 0 | 0.0 | 100.0 |
| vle | id_site | ~6,317 | 0 | 0 | 526721.0 | 1077905.0 |
| vle | code_module | ~7 | 0 | 6,364 | None | None |
| vle | code_presentation | ~4 | 0 | 6,364 | None | None |
| vle | activity_type | ~20 | 0 | 6,364 | None | None |
| vle | week_from | ~31 | 5,243 | 5,243 | 0.0 | 29.0 |
| vle | week_to | ~31 | 5,243 | 5,243 | 0.0 | 29.0 |
| studentInfo | code_module | ~7 | 0 | 32,593 | None | None |
| studentInfo | code_presentation | ~4 | 0 | 32,593 | None | None |
| studentInfo | id_student | ~29,229 | 0 | 0 | 3733.0 | 2716795.0 |
| studentInfo | gender | ~2 | 0 | 32,593 | None | None |
| studentInfo | region | ~12 | 0 | 32,593 | None | None |
| studentInfo | highest_education | ~5 | 0 | 32,593 | None | None |
| studentInfo | imd_band | ~11 | 1,111 | 32,593 | None | None |
| studentInfo | age_band | ~3 | 0 | 32,593 | None | None |
| studentInfo | num_of_prev_attempts | ~7 | 0 | 0 | 0.0 | 6.0 |
| studentInfo | studied_credits | ~62 | 0 | 0 | 30.0 | 655.0 |
| studentInfo | disability | ~2 | 0 | 32,593 | None | None |
| studentInfo | final_result | ~4 | 0 | 32,593 | None | None |
| studentRegistration | code_module | ~7 | 0 | 32,593 | None | None |
| studentRegistration | code_presentation | ~4 | 0 | 32,593 | None | None |
| studentRegistration | id_student | ~29,229 | 0 | 0 | 3733.0 | 2716795.0 |
| studentRegistration | date_registration | ~329 | 45 | 45 | -322.0 | 167.0 |
| studentRegistration | date_unregistration | ~426 | 22,521 | 22,521 | -365.0 | 444.0 |
| studentAssessment | id_assessment | ~186 | 0 | 0 | 1752.0 | 37443.0 |
| studentAssessment | id_student | ~23,518 | 0 | 0 | 6516.0 | 2698588.0 |
| studentAssessment | date_submitted | ~321 | 0 | 0 | -11.0 | 608.0 |
| studentAssessment | is_banked | ~2 | 0 | 0 | 0.0 | 1.0 |
| studentAssessment | score | ~103 | 173 | 173 | 0.0 | 100.0 |
| studentVle | code_module | ~7 | 0 | 10,655,280 | None | None |
| studentVle | code_presentation | ~4 | 0 | 10,655,280 | None | None |
| studentVle | id_student | ~26,709 | 0 | 0 | 6516.0 | 2698588.0 |
| studentVle | id_site | ~6,179 | 0 | 0 | 526721.0 | 1049562.0 |
| studentVle | date | ~298 | 0 | 0 | -25.0 | 269.0 |
| studentVle | sum_click | ~501 | 0 | 0 | 1.0 | 6977.0 |

## 15 giả thuyết

| # | Giả thuyết | Đoán | Dòng vi phạm | Thực tế | |
|--:|---|---|--:|---|---|
| 1 | id_student là khoá của studentInfo | sai | 3,808 | sai |  |
| 2 | Mọi score nằm trong 0..100 | đúng | 0 | đúng |  |
| 3 | Không có score thiếu | sai | 173 | sai |  |
| 4 | sum_click luôn > 0 | đúng | 0 | đúng |  |
| 5 | studentVle không trùng hoàn toàn | đúng | 787,170 | sai | đoán trật |
| 6 | Không có click trước ngày khai giảng (date<0) | sai | 688,988 | sai |  |
| 7 | Ngày click không vượt độ dài khoá | đúng | 0 | đúng |  |
| 8 | Mọi bài thi (Exam) có ngày | sai | 11 | sai |  |
| 9 | Tổng trọng số TMA+CMA mỗi khoá = 100 | sai | 3 | sai |  |
| 10 | Người Withdrawn luôn có ngày huỷ | đúng | 93 | sai | đoán trật |
| 11 | Chỉ người Withdrawn có ngày huỷ | đúng | 9 | sai | đoán trật |
| 12 | Không có click sau ngày huỷ | sai | 29,440 | sai |  |
| 13 | imd_band không thiếu | sai | 1,111 | sai |  |
| 14 | imd_band cùng một định dạng (đều có %) | đúng | 3,516 | sai | đoán trật |
| 15 | Đăng ký luôn trước khi huỷ | đúng | 0 | đúng |  |
