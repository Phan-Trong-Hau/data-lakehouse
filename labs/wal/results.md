# WAL lab (máy sinh)

## Sự kiện

| LSN | xid | Nội dung |
|---|---|---|
| 0/1E83338 | 1094 | `BEGIN 1094` |
| 0/1E83338 | 1094 | `table public.wal_lab: INSERT: id[integer]:1 v[text]:'a'` |
| 0/1E83448 | 1094 | `COMMIT 1094` |
| 0/1E83448 | 1095 | `BEGIN 1095` |
| 0/1E83448 | 1095 | `table public.wal_lab: UPDATE: id[integer]:1 v[text]:'b'` |
| 0/1E834C0 | 1095 | `COMMIT 1095` |
| 0/1E834C0 | 1096 | `BEGIN 1096` |
| 0/1E834C0 | 1096 | `table public.wal_lab: DELETE: id[integer]:1` |
| 0/1E83530 | 1096 | `COMMIT 1096` |

Với REPLICA IDENTITY FULL, DELETE mang cả giá trị cũ: `table public.wal_lab: DELETE: id[integer]:2 v[text]:'x'`

## Giao dịch dài

Ghi trước (id 10) nhưng commit sau: slot phát `short` trước, `long` sau. Thứ tự phát là thứ tự **commit**, không phải thứ tự ghi; LSN của bản ghi `long` nhỏ hơn của `short`.

## Slot treo, có trần

| WAL sinh thêm | wal_status | MB giữ lại |
|--:|---|--:|
| ~25 MB | reserved | 35 |
| ~50 MB | reserved | 69 |
| ~75 MB | reserved | 102 |
| ~100 MB | lost | 0 |

Trần `max_slot_wal_keep_size` = 128MB. Sau đó thư mục WAL còn 101 MB: đĩa được cứu, nhưng slot `lost` phải chụp lại từ đầu. Không có trần thì WAL lớn tới khi đầy đĩa và nguồn ngừng ghi.
