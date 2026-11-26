# Chấm luật chất lượng (máy sinh)

limits.json sha256 01d44716ba1d; 5 tháng giữ riêng cho mỗi ô; biến thể lỗi khác lúc viết luật.

Ô = số tháng bắt được bằng đúng luật / bằng bất kỳ luật nào.

| Lỗi | Luật kỳ vọng | Thấp | Vừa | Cao |
|---|---|--:|--:|--:|
| missing_column | schema_columns | 5/5 | 5/5 | 5/5 |
| extra_column | schema_columns | 5/5 | 5/5 | 5/5 |
| type_change | type | 5/5 | 5/5 | 5/5 |
| column_order | column_order | 5/5 | 5/5 | 5/5 |
| bad_encoding | encoding | 5/5 | 5/5 | 5/5 |
| null_rise | null_rate | 0/0 | 0/0 | 5/5 |
| empty_for_null | blank | 5/5 | 5/5 | 5/5 |
| odd_default | reference | 5/5 | 5/5 | 5/5 |
| exact_duplicate | exact_duplicate | 5/5 | 5/5 | 5/5 |
| near_duplicate | near_duplicate | 0/2 | 0/0 | 0/5 |
| reused_key | key_conflict | 5/5 | 5/5 | 5/5 |
| orphan | reference | 5/5 | 5/5 | 5/5 |
| swapped_relation | swapped | 5/5 | 5/5 | 5/5 |
| out_of_domain | range | 5/5 | 5/5 | 5/5 |
| unit_change | unit | 5/5 | 5/5 | 5/5 |
| decimal_comma | decimal_comma | 5/5 | 5/5 | 5/5 |
| timezone | hour_profile | 5/5 | 5/5 | 5/5 |
| future_date | future | 5/5 | 5/5 | 5/5 |
| missing_partition | partition_missing | 5/5 | 5/5 | 5/5 |
| extra_partition | partition_extra | 5/5 | 5/5 | 5/5 |
| late | lateness | 5/5 | 5/5 | 5/5 |
| volume_drop | volume | 2/2 | 5/5 | 5/5 |
| skew | mix | 0/0 | 5/5 | 5/5 |
| new_category | category | 5/5 | 5/5 | 5/5 |
| metric_redefined | mean_level | 5/5 | 5/5 | 5/5 |

Recall đúng luật: 342/375 = 0.912. Recall bất kỳ luật: 349/375 = 0.931.

Precision theo luật = lần kêu đúng lỗi kỳ vọng / mọi lần kêu (tháng lỗi + 200 tháng sạch).

| Luật | Kêu đúng | Kêu vì lỗi khác | Kêu ở tháng sạch | Precision |
|---|--:|--:|--:|--:|
| schema_columns | 30 | 0 | 0 | 1.00 |
| column_order | 15 | 0 | 0 | 1.00 |
| type | 15 | 0 | 0 | 1.00 |
| decimal_comma | 15 | 0 | 0 | 1.00 |
| encoding | 15 | 0 | 0 | 1.00 |
| range | 15 | 15 | 0 | 0.50 |
| category | 15 | 0 | 0 | 1.00 |
| null_rate | 5 | 0 | 0 | 1.00 |
| blank | 15 | 0 | 0 | 1.00 |
| partition_missing | 15 | 0 | 0 | 1.00 |
| volume | 12 | 0 | 0 | 1.00 |
| exact_duplicate | 15 | 0 | 0 | 1.00 |
| near_duplicate | 0 | 0 | 0 | 0.00 |
| key_conflict | 15 | 0 | 0 | 1.00 |
| reference | 30 | 0 | 0 | 1.00 |
| swapped | 15 | 0 | 0 | 1.00 |
| unit | 15 | 32 | 3 | 0.30 |
| mean_level | 15 | 30 | 0 | 0.33 |
| mix | 10 | 10 | 0 | 0.50 |
| hour_profile | 15 | 27 | 1 | 0.35 |
| future | 15 | 7 | 0 | 0.68 |
| partition_extra | 15 | 24 | 0 | 0.38 |
| lateness | 15 | 0 | 0 | 1.00 |

Cảnh báo nhầm: 4 lần kêu trên 4600 lượt kiểm = 0.0009; thời gian 19 s.
