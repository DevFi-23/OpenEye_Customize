# Bước S2.2: khối activation `pe_iact_unit` (2026-12-01)

Bạn đồng ý ngày 2026-12-01. Đây là khối RTL thứ hai của `pe_b`, theo thiết kế ở `2026-11-30_pe_b_interface.md` mục 4.

**Chưa nối vào thiết kế:** `PE.v`, `PE_cluster.v` và Python không đổi.

## 1. Khối

`hdl/pe_iact_unit.v`, khoảng 260 dòng, thay cho phần activation của `PE.v`:
- `data_pipeline_iact`, SPad địa chỉ và SPad dữ liệu iact (dòng 2186–2216);
- phần duyệt activation của hai FSM: LOADING_1–2, `next_iact` / `iact_addr_count` của FSM sparse, `iact_channel` của FSM dense.

**Phía ghi: không đổi.** Khối dùng nguyên `data_pipeline_iact.v`, với cùng tham số như trong `PE.v`.
- **Sparse:** bỏ số 0, gắn cho mỗi ô một tag 4 bit là vị trí 0-based trong lượt. SPad địa chỉ lưu số ô tích luỹ theo từng nhóm C0 vị trí.
- **Dense:** lưu mọi activation, không có SPad địa chỉ.
- `load_clear_i` = `compute_pe | enable_stream_i` của `PE.v`.

**Phía đọc: luồng token valid / ready**, gồm {`tok_value_o`, `tok_col_o`, `tok_last_o`}.
- `tok_col_o` = tag (sparse) hoặc chỉ số ô (dense); cả hai đều bằng vị trí, tức chỉ số cột weight (O1).
- Số token N của lượt, giống hai FSM của `PE.v`:
  - **sparse:** N = SPad địa chỉ[`cfg_iact_addr_max − 1`], đọc ở chu kỳ `pass_start`;
  - **dense:** N = C0 × `cfg_iact_addr_max`.
- **Thời gian:** token đầu ở `pass_start` + 2 (sparse: SPad địa chỉ rồi SPad dữ liệu), + 1 (dense). Sau đó mỗi chu kỳ một token nếu bên nhận luôn sẵn sàng.
- **FIFO sâu 2:**
  - Quyết định đọc SPad qua thanh ghi: ô trong FIFO + lần đọc đang bay < 2, đếm trước lần lấy ra của chu kỳ đó. Không có đường tổ hợp từ `tok_ready_i` về địa chỉ SPad.
  - Ô vừa đọc từ SPad đi thẳng ra đầu ra khi FIFO trống, nên được lấy ngay trong chu kỳ nó tới, như `fifo_model.py`.
- Khi bộ ghi đang dùng cổng SPad, bộ đọc chờ chứ không mất lần đọc.

Phép kiểm chỉ chạy trong mô phỏng:
- `$fatal` nếu `pass_start` tới khi lượt trước chưa đọc xong.
- `$error` nếu một ô chưa đọc của lượt bị ghi đè.
- `$error` nếu N đọc từ SPad địa chỉ khác số ô bộ ghi đã lưu (mục 4).

## 2. Lỗi thấy trong lúc test (đã sửa trước khi đo)

1. **Lỗi của khối:** ở chu kỳ `pass_start`, bộ đọc vẫn thấy N của lượt trước (`n_known` còn 1) và đọc sớm một ô với N đó.
   - Biểu hiện: token đầu ra ở +1, cờ `last` sai, có token thừa ở lượt toàn 0.
   - Sửa: che `n_known` ở chu kỳ `pass_start`, và xoá nó khi lượt kết thúc.
2. **Lỗi của testbench (2 chỗ):**
   - Xung `pass_start` / `load_clear` bị hạ trước cạnh đồng hồ.
   - Với C0 = 1, testbench gửi 2 activation mỗi word. Nhưng `data_pipeline_iact` khi `first_spad_max_i == 1` luôn đọc ô 0 của word, nên cluster gửi 1 activation mỗi word và mỗi chu kỳ.

## 3. Kiểm chứng

**Test khối** (`test/cocotb_pe_b/test_pe_iact_unit.py`, Icarus). Mỗi lượt:
- C0 = 1–5, `addr_max` = 1–4, tức 1–15 vị trí (sparse) hoặc 1–16 (dense);
- tỉ lệ số 0 là 0 / 30 / 70 / 100 %;
- nạp qua bộ ghi thật theo đúng giao thức của cluster (word 24 / 16 bit, mỗi ô giữ 1 chu kỳ, khoảng nghỉ ngẫu nhiên; C0 = 1 thì 1 activation mỗi word);
- rồi `load_clear`, `pass_start`.

Bên nhận có 4 kiểu:
- luôn sẵn sàng (kiểm cả thời gian: token đầu ở +2 / +1, sau đó mỗi chu kỳ một token);
- ngẫu nhiên 50 %;
- như khối weight: một token mỗi 2, 3 hoặc 8 chu kỳ.

Trong 40 % số lượt, lượt sau được nạp ngay khi token cuối vừa hiện ra, trong lúc bên nhận còn đang lấy các token trước.

| | Kết quả |
|---|---|
| Sparse (word 24 và 12 bit) và dense (16 và 8 bit) × 4 seed × 60 lượt | **16 / 16 PASS**, 4.817 token, 150 lượt rỗng, 146 lượt kiểm thời gian; không có `$error` / `$fatal` nào của khối |
| Độ mạnh của test: `mutants.py`, 9 bản RTL cố tình làm sai (N cũ ở chu kỳ `pass_start`, bỏ đường thẳng qua FIFO, đọc khi FIFO đã đầy, `last` sớm 1, mất chỉ số cột dense, N sparse tính như dense, con trỏ đọc không về 0, FIFO giữ ô đầu cũ, `busy` không bao giờ hạ) | **9 / 9 bị bắt** (`mutants.txt`) |
| Lint Verilator 5.020 `-Wall`, riêng khối, sparse / dense | 0 cảnh báo ở file mới; các cảnh báo còn lại nằm ở `data_pipeline_iact.v`, có sẵn, không sửa |
| `tools/lint_check.py` (cả thiết kế) | 436, 0 mới |

Chạy lại:
```
venv/bin/python -m pytest -q test/cocotb_pe_b/test_pe_iact_unit.py
venv/bin/python doc/experiments/2026-12-01_s2_2_pe_iact_unit/mutants.py
```

## 4. Phát hiện #53: lượt sparse 16 vị trí mất activation (giới hạn của bộ ghi cũ)

Trong `data_pipeline_iact.v`, phép so biên nhóm là `transmission_counter >= data_storage_1 + first_spad_max_i`, cả ba toán hạng đều 4 bit.
- Khi nhóm cuối kết thúc ở vị trí 16 (C0 × `addr_max` = 16, ví dụ C0 = 4 và `addr_max` = 4), tổng 12 + 4 tràn về 0.
- Các vị trí 13–15 vì thế bị đếm sang ô thứ 5, 6, … của SPad địa chỉ, trong khi N được đọc ở ô thứ 4. N thiếu các activation đó.
- Ngoài ra, SPad địa chỉ chỉ rộng 4 bit, nên 16 activation khác 0 cho N = 0.

`PE.v` đọc N ở cùng ô, nên cũng sai như vậy. Đây không phải lỗi của `pe_iact_unit`, mà là giới hạn sẵn có của định dạng: **lượt sparse tối đa 15 vị trí**.
- Kernel 3×3 cho C0 × 3 ≤ 15 với C0 ≤ 5, nên các test hiện tại có lẽ chưa chạm tới. Điều này chưa được kiểm.
- Phép kiểm "N khác số ô đã lưu" trong `pe_iact_unit` sẽ báo nếu một ca thật chạm tới, khi chạy hệ thống ở S2.5.
- Testbench giới hạn lượt sparse ở 15 vị trí; bản dense vẫn thử 16.

## 5. Bước tiếp theo

S2.3 `pe_wght_unit`:
- giữ nguyên `data_pipeline_wght` làm bộ ghi;
- bộ đọc cột CSC (con trỏ cuối, đọc trước đầu/cuối của token kế tiếp; cột 1 word và cột rỗng phải không có chu kỳ trống, theo S2.0) và dense (`tok_col` × `cfg_wpc`);
- luồng beat ra `pe_mac_unit`.
