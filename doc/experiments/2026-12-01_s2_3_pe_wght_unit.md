# Bước S2.3: khối weight `pe_wght_unit` (2026-12-01)

Bạn đồng ý ngày 2026-12-01. Đây là khối RTL thứ ba của `pe_b`, theo thiết kế ở `2026-11-30_pe_b_interface.md` mục 5.

**Chưa nối vào thiết kế:** `PE.v`, `PE_cluster.v` và Python không đổi.

## 1. Khối

`hdl/pe_wght_unit.v`, khoảng 400 dòng, thay cho phần weight của `PE.v`:
- `data_pipeline_wght`, SPad địa chỉ / dữ liệu weight;
- phần tìm cột của FSM sparse (`wght_addr_vec`, `wght_data_start/end(_pre)`, LOADING_2–5);
- `wght_filter` / `wght_data_vec` của FSM dense.

**Phía ghi: không đổi.** Khối dùng nguyên `data_pipeline_wght.v`, với cùng tham số như `PE.v`.

**Phía đọc:** nhận token từ `pe_iact_unit`, đưa beat ra `pe_mac_unit`.
- Một beat ở chu kỳ t mang word SPad đọc ở t−1, activation của token, và với mỗi làn: địa chỉ psum và cờ bật.
- **CSC:**
  - Địa chỉ psum = vị trí filter chạy trong cột: 0 ở word đầu của cột, rồi + overhead + 1 mỗi ô. Đúng như `psum_spad_addr_mem + wght_data_spad_oh_acc` của `PE.v`.
  - Mọi làn đều bật, như `PE.v` (ô đệm có weight 0).
  - **Tầng F** nhận token kế tiếp và lấy đầu / cuối cột từ SPad địa chỉ (1 cổng; con trỏ cuối: cột c = [A[c−1], A[c])):
    - cột 0 bắt đầu ở 0;
    - cột ngay sau cột trước bắt đầu ở con trỏ cuối của cột trước, nên chỉ 1 lần đọc;
    - các cột khác cần 2 lần đọc.
  - Lần đọc cho token được phát ngay trong chu kỳ nhận token, và kết quả được dùng ngay trong chu kỳ nó ra.
  - **Tầng E** đọc các word của cột, mỗi chu kỳ một word, và nhận cột kế tiếp ngay ở word cuối của cột hiện tại.
- **Dense:**
  - Không có tầng F. Địa chỉ word là bộ đếm chạy suốt lượt (token i, word k: i × `cfg_wpc` + k, vì token là mọi vị trí theo thứ tự), nên không cần phép nhân.
  - Địa chỉ psum = k × PM + p, làn bật khi < M0.
- **E rỗng:** cột sẵn sàng được đọc ngay trong chu kỳ đó (dense: token tới ở +1, beat ở +2, như `PE.v`).
- **Các cổng điều khiển:**
  - `run_i` (từ `pe_ctrl`) chặn việc đọc, để beat đầu ra đúng lúc `PE.v` ra (+5 sparse, +2 dense).
  - `last_beat_o` đánh dấu beat cuối của lượt.
  - `done_o` lên khi lượt hết beat.

**Thời gian giữa các cột (CSC):**
- Cột tiếp nối cột trước: 1 lần đọc. Vì vậy **cột 1 word cũng không có chu kỳ trống**; `PE.v` mất 1 chu kỳ sau mỗi cột 1 word không phải cột cuối (S2.0).
- Cột không tiếp nối (activation 0 ở giữa) sau một cột 1 word: 1 chu kỳ trống. SPad địa chỉ 1 cổng không thể cho 2 lần đọc trong 1 chu kỳ.

**Cột rỗng (0 word):** bộ mã hoá của dự án biến cột toàn 0 thành 1 word (0, M0−1), nên định dạng thật không có cột rỗng. Khối vẫn xử lý được (bỏ qua cột, không ra beat), nhưng **trường hợp này chưa được test**, vì không tạo được bằng bộ mã hoá.

## 2. Kiểm chứng

**Test khối** (`test/cocotb_pe_b/test_pe_wght_unit.py`, Icarus, PM 2, kích thước SPad của bản FPGA: 192 word, 64 ô địa chỉ, 32 psum). Mỗi lượt:
- ma trận weight C = 1–15 cột × M0 filter, 0–100 % weight bằng 0;
- mã hoá bằng **chính bộ mã hoá của dự án**: `conv_wght_encoding.encode_columns`; chế độ raw (FC) dùng layout dense với `raw_wght` = 1; bản dense dùng 2 weight 8 bit mỗi word;
- nạp qua bộ ghi cũ, mỗi chu kỳ một word; rồi `load_clear`, `pass_start`;
- token: mọi cột, hoặc một tập con theo thứ tự (activation 0); token tới ở +2 (sparse) / +1 (dense) như `pe_iact_unit`, liên tục hoặc có khoảng trống ngẫu nhiên.

Kỳ vọng tính từ ma trận weight. Testbench kiểm:
- **nội dung:** chuỗi beat (activation, weight từng làn, filter của mỗi weight khác 0 làm địa chỉ psum, cờ bật làn ở dense); `last_beat_o` ở đúng beat cuối; `done_o` sau beat cuối;
- **thời gian** (khi token luôn sẵn sàng):
  - dense: 0 chu kỳ trống, beat đầu ở +2;
  - CSC: chỉ cho phép chu kỳ trống ở chỗ mô hình mục 1 dự đoán, nên chuỗi cột tiếp nối, kể cả cột 1 word, phải không có chu kỳ trống;
  - có chặn `run_i` tới +4: beat đầu ở +5.

| | Kết quả |
|---|---|
| CSC (gồm 54 lượt raw) và dense × 4 seed × 50 lượt | **8 / 8 PASS**, 11.627 beat (4.338 CSC / raw, 7.289 dense), 467 cột 1 word, 288 lượt kiểm thời gian |
| Độ mạnh của test: `mutants.py`, 11 bản RTL cố tình làm sai (luôn 2 lần đọc, cột sau bắt đầu lệch 1 word, dùng con trỏ cuối trễ 1 chu kỳ, không reset vị trí filter ở cột mới, bỏ overhead, làn 1 dense lấy filter của làn 0, bật làn đệm dense, bỏ đọc ngay, thừa 1 word mỗi cột, `last_beat_o` ở mọi cột, `done_o` sớm) | **11 / 11 bị bắt** (`mutants.txt`) |
| Lint Verilator 5.020 `-Wall`, riêng khối, CSC / dense, PM 1 / 2 / 4 | 0 cảnh báo ở file mới; còn lại là cảnh báo sẵn có của `data_pipeline_wght.v` |
| Icarus biên dịch, CSC / dense | được |
| `tools/lint_check.py` (cả thiết kế) | 436, 0 mới |

Chạy lại:
```
venv/bin/python -m pytest -q test/cocotb_pe_b/test_pe_wght_unit.py
venv/bin/python doc/experiments/2026-12-01_s2_3_pe_wght_unit/mutants.py
```

**Giới hạn của test:**
- PM chỉ thử bằng 2, vì `data_pipeline_wght` và bộ mã hoá chỉ giải mã 2 ô mỗi word.
- Cột rỗng không được thử (mục 1).

## 3. Bước tiếp theo

S2.4:
- `pe_ctrl`: giải mã `data_stream_i`, FSM theo lượt; thời gian ready / `run_i` / vào WAIT theo S2.0: sparse WAIT = bắt đầu + 5 + số beat, dense = bắt đầu + số beat.
- `pe_b`: nối 4 khối, cùng cổng với `PE`.
- Test chạy `PE` cũ và `pe_b` cạnh nhau với cùng chuỗi lượt ngẫu nhiên: so psum đọc ra từng bit, và so các tín hiệu ready / enable theo từng chu kỳ.
