# Chấm luật, lần 2 trên biến thể chưa mở (máy sinh)

limits.json sha256 01d44716ba1d; 5 tháng giữ riêng cho mỗi ô; biến thể lỗi khác lúc viết luật.

Ô = số tháng bắt được bằng đúng luật / bằng bất kỳ luật nào.

| Lỗi | Luật kỳ vọng | Thấp | Vừa | Cao |
|---|---|--:|--:|--:|
| missing_column | schema_columns | 5/5 | 5/5 | 5/5 |
| extra_column | schema_columns | 5/5 | 5/5 | 5/5 |
| type_change | type | 5/5 | 5/5 | 5/5 |
| column_order | column_order | 5/5 | 5/5 | 5/5 |
| bad_encoding | encoding | 2/2 | 1/1 | 3/3 |
| null_rise | null_rate | 0/0 | 1/1 | 5/5 |
| empty_for_null | blank | 5/5 | 5/5 | 5/5 |
| odd_default | reference | 5/5 | 5/5 | 5/5 |
| exact_duplicate | exact_duplicate | 5/5 | 5/5 | 5/5 |
| near_duplicate | near_duplicate | 4/5 | 3/5 | 4/5 |
| reused_key | key_conflict | 5/5 | 5/5 | 5/5 |
| orphan | reference | 5/5 | 5/5 | 5/5 |
| swapped_relation | swapped | 5/5 | 5/5 | 5/5 |
| out_of_domain | range | 5/5 | 5/5 | 5/5 |
| unit_change | unit | 5/5 | 5/5 | 5/5 |
| decimal_comma | decimal_comma | 5/5 | 5/5 | 5/5 |
| timezone | hour_profile | 3/3 | 5/5 | 4/4 |
| future_date | future | 5/5 | 5/5 | 5/5 |
| missing_partition | partition_missing | 5/5 | 5/5 | 5/5 |
| extra_partition | partition_extra | 5/5 | 5/5 | 5/5 |
| late | lateness | 5/5 | 5/5 | 5/5 |
| volume_drop | volume | 0/0 | 5/5 | 5/5 |
| skew | mix | 0/0 | 5/5 | 5/5 |
| new_category | category | 5/5 | 5/5 | 5/5 |
| metric_redefined | mean_level | 5/5 | 5/5 | 5/5 |

Recall đúng luật: 340/375 = 0.907. Recall bất kỳ luật: 344/375 = 0.917.

Precision theo luật = lần kêu đúng lỗi kỳ vọng / mọi lần kêu (tháng lỗi + 200 tháng sạch).

| Luật | Kêu đúng | Kêu vì lỗi khác | Kêu ở tháng sạch | Precision |
|---|--:|--:|--:|--:|
| schema_columns | 30 | 0 | 0 | 1.00 |
| column_order | 15 | 0 | 0 | 1.00 |
| type | 15 | 0 | 0 | 1.00 |
| decimal_comma | 15 | 0 | 0 | 1.00 |
| encoding | 6 | 0 | 0 | 1.00 |
| range | 15 | 6 | 0 | 0.71 |
| category | 15 | 0 | 0 | 1.00 |
| null_rate | 6 | 0 | 0 | 1.00 |
| blank | 15 | 0 | 0 | 1.00 |
| partition_missing | 15 | 0 | 0 | 1.00 |
| volume | 10 | 24 | 0 | 0.29 |
| exact_duplicate | 15 | 0 | 0 | 1.00 |
| near_duplicate | 11 | 2 | 0 | 0.85 |
| key_conflict | 15 | 0 | 0 | 1.00 |
| reference | 30 | 0 | 0 | 1.00 |
| swapped | 15 | 0 | 0 | 1.00 |
| unit | 15 | 24 | 3 | 0.36 |
| mean_level | 15 | 26 | 1 | 0.36 |
| mix | 10 | 15 | 1 | 0.38 |
| hour_profile | 12 | 23 | 0 | 0.34 |
| future | 15 | 15 | 0 | 0.50 |
| partition_extra | 15 | 15 | 0 | 0.50 |
| lateness | 15 | 8 | 0 | 0.65 |

Cảnh báo nhầm: 5 lần kêu trên 4600 lượt kiểm = 0.0011; thời gian 21 s.
