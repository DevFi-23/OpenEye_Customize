# Đổi sparse / dense theo từng layer lúc chạy, chế độ (0,1) và lỗi #48 (2026-12-05)

Yêu cầu ngày 2026-12-05: "triển khai hướng có thể đổi được sparse và dense lúc chạy, giữ cả 2 bộ định dạng, kiểm chứng, chế độ (0,1) là gì tại sao bị chặn tìm nguyên nhân và đưa ra giải pháp tốt nhất dù có thể thay đổi RTL nhiều, tìm nguyên nhân weight dense chặn số filter lẻ mỗi PE …". Bạn cho phép sửa RTL cho việc này. Phần VGG16-CIFAR nằm ở `doc/experiments/2026-12-05_vgg16_capacity.md`.

Tóm tắt:
- **Định dạng theo layer lúc chạy:** tham số dựng mới `SPARSITY_RUNTIME_EN`.
  - Mặc định 0: mọi bản dựng cũ giữ nguyên logic.
  - Bằng 1: phần cứng giữ cả hai định dạng của cả hai toán hạng. Mỗi layer chọn bằng 2 bit trong word cấu hình (`layer_iact_dense`, `layer_wght_dense`).
  - Một layer chạy trên bản runtime cho đúng số chu kỳ của bản dựng cố định tương ứng (đo: mục 5).
- **(0,1)** (activation dense, weight CSC): chỉ bị chặn bằng chính sách, từ thời `PE.v`. `pe_b` làm đúng chế độ này, nên đã bỏ chặn: có bản dựng (0,1) cố định, và mã `01` cho từng layer.
- **#48** (weight dense, số filter lẻ mỗi PE):
  - Nguyên nhân: Python cắt khối weight ngắn hơn số word PE đọc.
  - Sửa bằng Python: khối weight căn theo cột. Chặn `check_dense_wght_slots` đã bỏ.

## 1. Ý tưởng

Trước đây định dạng là của bản dựng: `IACT_SPARSITY_EN` / `WGHT_SPARSITY_EN` cố định cho mọi layer. Bước S3 cho thấy mỗi định dạng thắng ở chỗ khác nhau:
- weight dense (8 bit) bớt 33–40 % word DMA weight và thường nhanh hơn. CSC chỉ thắng khi weight có ≥ 40 % số 0.
- activation sparse thắng sau ReLU (nhiều số 0). Sau SiLU / Leaky ReLU hay ở ảnh đầu vào, activation gần như không có số 0, nên lợi ích chỉ còn vài chu kỳ mỗi lượt.

Bản runtime giữ cả hai bộ định dạng:
- Cờ dựng nghĩa là "có khả năng": `IACT_SPARSITY_EN = 1` thì PE có bộ bỏ số 0 activation, `WGHT_SPARSITY_EN = 1` thì PE đọc được cột CSC 12 bit.
- Bit của layer tắt khả năng đó cho riêng layer ấy.
- Mã định dạng của layer gồm hai chữ số `IW` (1 = nén, 0 = dense): `11` sparse/CSC, `10` activation sparse + weight dense, `01`, `00`.

## 2. Thiết kế

### 2.1 Bit cấu hình

| Chặng | Nội dung |
|---|---|
| `test/cocotb_fpga/regmap.yaml` | Hai trường 1 bit `layer_iact_dense`, `layer_wght_dense`, đặt vào chỗ trống: số word trạng thái (`TRANSMISSIONS`) không đổi ở cả 128 cấu hình đã thử (CR 1/2/4/8 × CC 1/2 × X 2/4 × Y 3/4 × DMA 32/64 × BRANCHES 1/2) |
| `OpenEye_FPGA.v` | `rt_iact_dense = SPARSITY_RUNTIME_EN && IACT_SPARSITY_EN && layer_iact_dense` (tương tự cho weight). Bản dựng không có định dạng nén hoặc không bật runtime: hằng 0 |
| `OpenEye_Parallel.v` | Hai cổng `iact_dense_i`, `wght_dense_i` (có thanh ghi như `raw_wght_i`). Gửi tới mọi PE ở bit 8 của word cấu hình thứ hai (C0) và thứ ba (M0); các bit này trước đây luôn bằng 0 |
| `pe_ctrl.v` | `csc = CSC_TIMING & ~(RUNTIME & stream_data[8])`, `iact_sparse = IACT_SPARSE & ~(RUNTIME & stream_data[17])`; mọi chỗ trước dùng hằng của bản dựng nay dùng hai dây này |

### 2.2 Đường weight: cùng luồng DMA với bản weight dense

Với layer weight dense, Python gửi đúng luồng của bản dựng `WGHT_SPARSITY_EN = 0` (8 bit mỗi weight, làn 16 bit). Phần cứng nới ra lúc ghi:
- `GET_WGHT` kết thúc một hàng bộ đệm weight sau `WGHT_ONE_WORD_DENSE` word DMA thay vì `WGHT_ONE_WORD_ALL_RAM`.
- Hàng ghi vào bộ đệm là `gen_wght_row_runtime`: mỗi weight 8 bit vào bit [7:0] của slot 12 bit, overhead = 0. Đây là đúng bố cục dense mà PE đọc ở layer như vậy (`conv_wght_encoding.encode_dense`).
- Bộ đệm weight vẫn rộng 288 bit, không thêm RAM.

| Cấu hình (CC 2, 3 GLB weight) | Hàng CSC | Hàng dense | Word DMA mỗi hàng |
|---|---|---|---|
| CR 1 | 144 bit | 96 bit | 3 → 2 (−33 %) |
| CR 2 (nền MNIST) | 288 bit | 192 bit | 5 → 3 (−40 %) |
| CR 4 | 576 bit | 384 bit | 9 → 6 (−33 %) |
| CR 8 | 1152 bit | 768 bit | 18 → 12 (−33 %) |

Activation không đổi gì ngoài PE. Slot activation vẫn 12 bit trên đường tới PE, vì bộ bỏ số 0 nằm trong bộ ghi của PE (`data_pipeline_iact`).

### 2.3 PE (`pe_b`)

| Khối | Sửa |
|---|---|
| `pe_ctrl` | Hai dây `csc_o`, `iact_sparse_o` theo layer (2.1). Điểm kết thúc lượt, chọn WAIT, `run_o`, `state_o` dùng hai dây này |
| `pe_iact_unit` + `data_pipeline_iact` | Cổng `sparse_i`; bộ ghi có cổng `keep_zeros_i`, và giữ cả số 0 khi layer dense. Độ dài lượt và địa chỉ đọc theo định dạng của layer |
| `pe_wght_unit` | Cổng `csc_i`, `iact_sparse_i`. Layer weight dense trên phần cứng CSC: bộ ghi chạy chế độ raw (cùng thời gian ghi), tầng F nghỉ, E đọc cột dense (nhảy cột `tok_col × ⌈M0/2⌉` khi activation sparse). Các mux cuối chọn giữa đường CSC và đường dense |
| `pe_b` | Bỏ phép chặn (0,1); nối dây giữa các khối |

Thời gian mỗi lượt theo mã của layer (giống hệt bản cố định cùng mã):

| Mã | Beat đầu | WAIT |
|---|---|---|
| `11`, `01` | s + 5 | L + 1 |
| `10` | s + 4 | L + 1 |
| `00` | s + 2 | L − 1 |

`psum_select` ở L + 2.

### 2.4 Python

- `src/open_eye/layer_formats.py` (mới):
  - `layer_view(params, code)`: tham số mà `LayerParameters` và các mapper của layer dùng. Với weight dense, các trường weight là của bản `WGHT_SPARSITY_EN = 0` (8 bit, làn 16 bit, bố cục dense). Trường activation giữ giá trị phần cứng.
  - `format_registers` ghi hai bit vào word trạng thái (Conv, Dense).
  - `layer_codes` đọc chính sách `OPENEYE_LAYER_MODES`:
    - để trống: mã của phần cứng;
    - một mã: áp cho mọi layer PE;
    - danh sách cách nhau bằng dấu phẩy: mỗi layer một mã, `-` cho pooling.
    - Mã đòi định dạng nén mà phần cứng không có thì bị cắt về dense, để một chính sách chạy được trên mọi bản dựng.
- `open_eye_parameters.py`:
  - `SPARSITY_RUNTIME_EN` lấy từ biến môi trường;
  - `check_sparsity_pair` nhận cả 4 cặp.
- `vh_file_creator.py` ghi `SPARSITY_RUNTIME_EN` vào `parameters_FPGA.vh`.
- Testbench (`OpenEye_FPGA_tb.py`):
  - dựng `LayerParameters` và luồng của từng layer bằng view của layer đó;
  - ghi mã từng layer vào log (`layer formats …`) và vào `profile.json` (`format`).

## 3. Chế độ (0,1)

**Là gì:** activation dense (PE giữ và nhân cả activation bằng 0), weight nén CSC (chỉ weight khác 0, kèm overhead 4 bit). Ở bản cố định, activation đi 8 bit (`TRANS_BITWIDTH_IACT` 16), weight 12 bit.

**Vì sao bị chặn:** không vì lỗi phần cứng, mà vì chính sách từ thời `PE.v`.
- `PE.v` chỉ có một cờ `SPARSITY_EN`: FSM sparse của nó gắn liền token activation khác 0 với việc tìm cột CSC, nên chưa từng có phần cứng (0,1).
- Khi tách cờ ở S1, ba chỗ chặn cặp này để không dựng thứ `PE.v` không làm được: `check_sparsity_pair` (Python), `PE_cluster.gen_sparsity_check`, `pe_b.gen_check_pair`.
- Đến S3, chặn vẫn được giữ với lý do "vô ích": weight hiếm khi có số 0.

**Vì sao nay bỏ được:** trong `pe_b`, tầng F tìm cột CSC theo chỉ số token, không quan tâm activation có nén hay không. Khi activation dense, mỗi vị trí là một token.
- Bench `pe_b` đã chạy (0,1) đúng từ bước R1.
- Ở mức hệ thống, (0,1) cố định PASS: Conv 8×1 538 chu kỳ, như (1,1) vì dữ liệu không có activation 0; test `fixed01_*`.

**Khi nào có ích:**
- layer có nhiều weight bằng 0 (≥ 40 %, ví dụ mạng đã tỉa) nhưng activation ít số 0: layer đầu (ảnh), sau SiLU / Leaky ReLU / hard-swish;
- trên bản runtime chỉ cần mã `01` cho layer đó. Tách hẳn một bản dựng (0,1) không đáng: bản runtime đã có, và (0,1) cố định chỉ bớt được bộ bỏ số 0 activation.

**Giải pháp chọn:** bỏ cả ba chỗ chặn và cho (0,1) làm mã theo layer. Không cần sửa RTL thêm.

## 4. #48: weight dense với số filter lẻ mỗi PE

**Nguyên nhân:**
- PE đọc, cho mỗi activation của lượt, ⌈M0/2⌉ word chứa filter của activation đó (một cột; word cuối đệm 0 khi M0 lẻ), tức N × ⌈M0/2⌉ word.
- Python đã xếp cột đúng như thế (`write_dense_wght_data_storage` đẩy cột kế tới biên word).
- Nhưng luồng, trường `used_wght_per_PE` và `trans_cycles_wght` chỉ dài ⌈N·M0/2⌉ word.
- Với M0 lẻ và N > 1, PE đọc quá khối và mọi weight sau đó lệch.
- Ví dụ 8×4×4 → 6: M0 = 3, N = 12, PE đọc 24 word, luồng chỉ có 18.
- Từ 2026-11-10 layer này bị `check_dense_wght_slots` từ chối.

**Các phương án:**

| Phương án | Sửa | Lợi / hại |
|---|---|---|
| A. Khối căn theo cột (**chọn**) | Python: số word mỗi PE = N × ⌈M0/2⌉ ở `used_wght_per_PE`, `trans_cycles_wght` và độ dài luồng (`wght_words_per_pe`) | Không sửa RTL; số chu kỳ tính của PE như cũ (PE vốn đọc N × ⌈M0/2⌉). Chỉ DMA / bộ đệm weight thêm một slot đệm mỗi cột (M0 = 3: 24 thay 18 word, +33 % word weight của layer đó). M0 chẵn không đổi gì |
| B. PE đọc cột xếp liền (RTL lớn) | Một word có thể chứa filter cuối của cột k và filter đầu của cột k+1. Hai làn MAC phải nhân với hai activation khác nhau trong cùng beat: mỗi làn chọn activation riêng, tầng E theo dõi biên cột giữa word | Bớt beat tính: ⌈N·M0/2⌉ thay N·⌈M0/2⌉ (M0 = 3: −25 %). Nhưng phải viết lại tầng E và đường activation của `pe_b`, thêm mux mỗi làn. M0 lẻ chỉ gặp với số filter không chia hết cho 2 × số nhóm PE (mạng thường dùng lũy thừa của 2), nên lợi ích thực tế nhỏ |
| C. Ánh xạ tránh M0 lẻ | Chia filter để M0 luôn chẵn | Không phải lúc nào cũng làm được; đổi bản đồ của mọi layer |

Chọn A: đúng ngay, không thêm phần cứng, không đổi chu kỳ tính. B ghi lại để làm khi có mạng thật cần.

**Weight CSC giữ khối ⌈N·M0/2⌉** như cũ: các cột mã hoá phải vừa khối. Một layer có cột lẻ mà không đủ số 0 để vừa thì vẫn dừng ở bộ mã hoá (ValueError), như trước. Mở rộng cho CSC (khối = độ dài mã hoá lớn nhất) là việc riêng.

**Kiểm:**
- Conv 3 và 5 filter mỗi PE đúng từng bit ở (0,0), (1,0), runtime `10` và `00` (mục 5).
- Chuỗi Conv → Conv có M0 lẻ thì layer giữa có 6 channel và gặp lỗi đã biết **#45** (layer giữa cần số channel chia hết cho 4). Đây là lỗi riêng, nên không đưa ca đó vào test.

## 5. Kiểm chứng

### 5.1 Mức PE (bước R1)

- Bench `test/cocotb_pe_b/test_pe_b.py`: 6 chế độ × 6 seed. Ba chế độ cố định (1,1), (0,0), (1,0); thêm (0,1) cố định và hai bản runtime (1,1, 1) / (1,0, 1). Ở bản runtime, mỗi layer chọn ngẫu nhiên một mã; mỗi seed gặp cả 4 mã.
- So psum với mô hình, so mốc thời gian từng lượt theo mã của layer.
- Kết quả: 36/36 PASS, cùng các bench khối và `data_pipeline` (tổng 99/99).
- 9 bản RTL cố tình làm sai (`2026-12-05_runtime_sparsity/mutants_r1.py`, kết quả `mutants_r1.txt`): 7 bị bắt. 2 bản sống sót tương đương chức năng:
  - `f_take_ungated`: đầu ra của tầng F bị mux bỏ khi weight dense;
  - `col_tag_only`: ở activation dense, tag bằng chỉ số.

### 5.2 Python, lint

- Unit test 669 PASS (thêm test cho `layer_formats`, (0,1), #48); 670 sau bản sửa testbench của mục 5.4 (`test_model_layer_kind`).
- Lint Verilator 5.020 `fpga`: 431 = baseline, 0 mới ở (1,1) và ở bản runtime.
- (1,0) / (0,0) / (0,1): cảnh báo như bản cùng cặp không runtime. (0,1) chỉ có các cảnh báo độ rộng activation 8 bit, giống (0,0).

### 5.3 Hệ thống, thử nhanh (Conv 8×1×4 → 4, Verilator)

| Bản dựng / mã | Chu kỳ | Word DMA | Ghi chú |
|---|---|---|---|
| (1,1) cố định | 538 | 196 | mốc |
| runtime, `11` | 538 | 196 | = (1,1) |
| runtime, `10` | 490 | 148 | = (1,0) cố định (490, bước S3) |
| runtime, `01` | 538 | 196 | dữ liệu không có activation 0 |
| runtime, `00` | 490 | 148 | |
| (0,1) cố định | 538 | 196 | lần đầu chạy ở mức hệ thống |

Test mới `test/cocotb_fpga/test_runtime_formats.py` (10 ca, kiểm từng bit mọi layer) và 2 ca #48 trong `test_dense_mode.py`: **12/12 PASS** (`2026-12-05_runtime_sparsity/systest/results.txt`).
- Đổi mã giữa các layer: `10,01`, `00,11`, `01,10`, `10,-,00`.
- M0 lẻ ở runtime `10` / `00`.
- (0,1) cố định: Conv → Conv, Conv → Pool → Conv.
- (1,0) cố định với M0 = 3.

### 5.4 Lô kiểm chứng (`2026-12-05_runtime_sparsity/verify.sh`, phần còn lại: `resume.sh`)

Lô dừng lúc 12:13 ngày 05/12 theo yêu cầu (tắt máy), chạy tiếp lúc 13:44 bằng `resume.sh`; `verify.log` ghi từng bước. Đã xong:

| Bước | Bản dựng / mã | Kết quả |
|---|---|---|
| R1 | runtime, mọi layer `11` | 12 ca mốc 12/12 PASS, **0 ca lệch chu kỳ** so với `baseline_2026-11-18` ((1,1)) |
| R2 | runtime, mọi layer `10` | 12/12 PASS, **0 ca lệch** so với (1,0) cố định (`baseline_2026-12-02_mixed`) |
| R3 | runtime, mọi layer `01` | 12/12 PASS, lưu `doc/perf/baseline_2026-12-05_rt01` |
| R4 | runtime, mọi layer `00` | 12/12 PASS, lưu `doc/perf/baseline_2026-12-05_rt00`. MNIST thật 202.895 chu kỳ = (0,0) cố định (`activation_2026-11-18/trained_relu_img0_dense.json`), giống từng layer và từng pha |
| R5 | runtime `10`, Bảng 3 | 16/16 PASS, **16 giống hệt** (1,0) cố định (`paper_table3_2026-12-02_mixed`), lưu `t3_rt10_partial/` (14 cấu hình Verilator trước khi dừng + 2 cấu hình cr1_x2_y3, cr8_x4_y4 chạy lại trên Icarus: `t3_rt10_rest/`) |
| F1 | (1,1) cố định (mặc định) | 12/12 PASS, **0 ca lệch** so với `baseline_2026-11-18` |
| F2 | (1,0) cố định | 12/12 PASS, **0 ca lệch** so với `baseline_2026-12-02_mixed` |
| F3 | (0,1) cố định (trước đây bị chặn) | 12/12 PASS, lưu `doc/perf/baseline_2026-12-05_fixed01`: **giống hệt 12/12** bản runtime `01` (`baseline_2026-12-05_rt01`) |
| F4 | (0,0) cố định, Bảng 3 (Icarus) | 16/16 PASS, **16 giống hệt** `paper_table3_2026-11-18_dense`, lưu `t3_dense/` |

Vậy một bản phần cứng runtime cho đúng số chu kỳ của cả bốn bản cố định ((1,1), (1,0), (0,1), (0,0)), chỉ bằng bit của layer; và các bản cố định không đổi chu kỳ sau khi thêm tham số runtime (mặc định 0).

Bước Vivado của `resume.sh` không chạy (exit 1 ở cả hai bản, 15:06): lỗi của script, không phải của Vivado. Lệnh `cmd.exe` chạy sau `cd /mnt/c` và ghi log vào đường dẫn tương đối `$D/vivado_<tên>.log`, không tồn tại khi đứng ở `/mnt/c`, nên shell không mở được file log và `cmd.exe` không được gọi (bước export vẫn đúng). Script mới `vivado_rerun.sh` dùng đường dẫn tuyệt đối và chạy sau khi `resume.sh` xong, để Vivado chạy một mình.

Hồi quy G1 (bản mặc định, Icarus): **266/266 PASS** (`regression_default/results.txt`).

Hồi quy G2 (bản runtime `10`): 265/266. Ca lỗi `test_bias_per_filter_trained_mnist` **mô phỏng đúng** (cocotb `PASS=1`, mọi phép kiểm bộ đệm và psum Dense khớp từng bit); chỉ phép kiểm cuối của test sai: test đếm dòng log `bias per filter on` (chờ 3) và thấy 6. Nguyên nhân ở testbench: với bản runtime, testbench ánh xạ mọi layer hai lần (lần đầu để lấy tên layer cho mã, lần sau theo view của layer), nên mỗi dòng log ánh xạ in hai lần. Sửa: `layer_formats.model_layer_kind` lấy loại layer từ tên layer của model (cùng phép phân loại với `LayerParameters`), mã có trước khi ánh xạ, mỗi layer ánh xạ một lần, kèm phép kiểm loại layer trùng với `LayerParameters`; unit test `test_model_layer_kind`. Không đổi RTL, không đổi chu kỳ. Chạy lại sau Vivado: `g2_recheck.sh` (ca lỗi ở bản runtime `10` và bản mặc định, `test_runtime_formats.py`, unit test).

Vivado (`vivado_rerun.sh`, chạy một mình; bảng đủ: `doc/synth/2026-12-05_route4ns_runtime_zu7ev/SUMMARY.md`):

| | (1,1) | (1,0) | (0,0) | **(0,1)** | **runtime** |
|---|---:|---:|---:|---:|---:|
| WNS sau route, xung 4 ns | +0,046 | +0,086 | +0,126 | +0,029 | +0,004 |
| LUT sau route | 59.698 | 46.636 | 43.944 | 57.539 (−3,6 %) | 66.208 (+10,9 %) |
| FF sau route | 41.547 | 32.481 | 30.743 | 39.727 | 43.130 (+3,8 %) |
| BRAM / URAM / DSP | 188 / 12 / 4 | 188 / 10 / 4 | 184 / 10 / 4 | 184 / 12 / 4 | 188 / 12 / 4 |
| LUT mỗi PE (sau tổng hợp) | 1.001 | 730 | 688 | 971 | 1.153 |

- Cả hai bản đạt 250 MHz, 0 ERROR. Bản runtime có 1 CRITICAL WARNING, đến từ lệnh báo cáo của `s26_detail.tcl` (quá
  nhiều đối tượng trong `report_timing -through`), không phải từ thiết kế.
- Bản runtime: gần như toàn bộ phần thêm nằm trong PE (mỗi PE giữ cả hai đường của mỗi toán hạng cùng bộ chọn theo
  layer); BRAM / URAM như (1,1). Đường xấu nhất (+0,004 ns) là dây từ `psum_pipeline` tới địa chỉ BRAM bộ đệm psum, 0 mức
  logic, 98 % là dây: đường đi dây tới hạn đã biết từ 2026-10-13, dài hơn khi thiết kế lớn hơn; không có logic runtime.
- So với bản (1,0) cố định (mã nhanh nhất khi cả mạng dùng một mã), bản runtime tốn +42 % LUT. Nó chỉ đáng khi mạng cần
  cả hai định dạng weight (layer đã tỉa cạnh layer dense); với weight MNIST đã huấn luyện, chọn mã theo layer chỉ được −0,1 %.

Chạy lại sau bản sửa testbench (`g2_recheck.sh`): ca lỗi PASS ở bản runtime `10` và ở bản mặc định; `test_runtime_formats.py` 10/10; unit 670 pass. Lô kiểm chứng xong.

### 5.5 Chu kỳ từng layer theo mã (`2026-12-05_runtime_sparsity/per_layer.py` → `per_layer.txt`)

Tổng 12 ca mốc: `11` 608.936, **`10` 569.098**, `01` 619.963, `00` 572.142. Chọn mã tốt nhất cho từng layer: khoảng 568.454 (ước lượng; chỉ −0,1 % so với `10` cho mọi layer).
- `10` thắng ở các Conv giữa mạng (MNIST thật, Conv 14×14×32→64: 106.986 so với 113.223 ở `11`).
- `00` nhỉnh hơn ở Conv đầu (ảnh không có số 0) và Dense (vài chục chu kỳ).
- `01` chậm nhất (+1,8 %): weight đã huấn luyện chỉ có 0–5 % số 0, CSC không bù được overhead.
- Lợi ích thật của việc đổi theo layer cần mạng có layer weight đã tỉa (≥ 40 % số 0): ở đó layer ấy dùng `11` / `01`, các layer khác `10`. Sẽ đo một ca minh hoạ sau lô.

## 6. Cách dùng

```bash
SPARSITY_RUNTIME_EN=1 OPENEYE_LAYER_MODES=10 venv/bin/python tools/run_profile.py -k model_mnist_real_c1
```

`OPENEYE_LAYER_MODES` nhận:
- một mã cho mọi layer;
- hoặc danh sách cách nhau bằng dấu phẩy, mỗi layer một mã, kể cả pooling (viết `-`).

Bản dựng thì đặt `SPARSITY_RUNTIME_EN=1` cùng các cờ như cũ, ví dụ `tools/export_vivado.py --set SPARSITY_RUNTIME_EN=1`.

## 7. Việc còn lại

- Chính sách tự chọn mã theo layer (ví dụ weight dense trừ khi ≥ 40 % weight bằng 0; activation dense khi đầu vào gần như không có số 0) cần biết weight trước khi dựng `LayerParameters`. Hiện testbench dựng DRAM sau. Làm khi cần.
- Đường activation gửi 8 bit thay 12 bit: 4 bit tag luôn bằng 0 trên đường tới PE (báo cáo 8, mục 2.2). Đây là tối ưu băng thông riêng, cần sửa RTL.
- CSC với M0 lẻ (khối theo độ dài mã hoá lớn nhất).
- #45 (layer giữa 6 / 10 channel).
