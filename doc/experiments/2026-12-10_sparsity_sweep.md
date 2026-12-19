# VGG16-narrow với các mức thưa khác nhau của activation và weight, 2026-12-10

Bạn yêu cầu chạy VGG16-narrow với các % thưa khác nhau của activation và weight, vẽ đường độ chính xác theo độ thưa
và đưa vào báo cáo tuần 11/12. **Python (huấn luyện, toolchain, testbench), không đổi RTL.** Thư mục kèm theo:
`doc/experiments/2026-12-10_sparsity_sweep/`. Báo cáo: `doc/reports/2026-12-11_TienDo/`.

## 1. Cách tạo độ thưa (phần cứng không đổi)

`models/train_cifar.py` thêm `--init` (bắt đầu từ checkpoint đã huấn luyện), `--prune F`, `--act-sparsity S`:

- **Weight**: prune theo độ lớn, mỗi layer Conv / Dense đặt về 0 tỉ lệ F weight có |w| nhỏ nhất; mặt nạ giữ chúng bằng 0
  khi huấn luyện tiếp. F = 30, 50, 70, 80, 90, 95 %.
- **Activation**: ngưỡng cố định theo kênh trước mỗi ReLU, ReLU(x − t_c), t_c = max(0, phân vị S của input ReLU kênh c
  trên 500 ảnh train), tính layer sau layer (đã có ngưỡng của layer trước). Ngưỡng gộp vào bias của filter khi gộp
  BatchNorm (`fold_with_shifts`), nên chip chạy như một bias khác. Khi fine-tune, scale / shift của BatchNorm giữ cố
  định (nếu không, mạng học lại shift và ngưỡng mất tác dụng). S = 60, 70, 80, 85, 90 %. Phạt L1 lên activation không
  dùng: với BatchNorm, mạng chỉ cần thu nhỏ thang đo để giảm phạt mà không tạo thêm số 0.
- Hai cách: không huấn luyện lại (`--epochs 0`) và fine-tune 3 epoch (`--epochs 3 --lr 0.01`, one-cycle); thêm 4 tổ
  hợp weight 70 / 90 % × activation ≥ 70 / 85 % (fine-tune).
- Kiểm: độ chính xác trước khi gộp (có hook ngưỡng) = sau khi gộp (ngưỡng trong bias), ví dụ prune 50 %: 86,40 % /
  86,40 %; act 70 %: 14,90 % / 14,90 %.

Script: `make_variants.sh` (21 biến thể, checkpoint vào `doc/demo_notebooks/vgg16_narrow_sparsity/`, git bỏ qua),
`eval_variants.sh` (độ chính xác số học chip, 10.000 ảnh, `eval_int8.py`), `rtl_variants.sh` (RTL, Verilator, ảnh 0,
profiler; nhiều tiến trình dùng chung một danh sách, khoá bằng `mkdir`), `eval_round.sh` (như `eval_variants.sh` với `--round-relu`), `round_relu_tb.py` + `run_round_relu.py` (RTL với act_round cho ReLU).

## 2. Thay đổi phụ

| Tệp | Thay đổi |
|---|---|
| `models/train_cifar.py` | `--init`, `--prune`, `--act-sparsity`; checkpoint ghi `prune`, `act_sparsity`, `act_shift`, `weight_zero_fraction` |
| `src/open_eye/data_create.py` | CIFAR-10 nạp một lần mỗi tiến trình, dưới khoá file: Keras giải nén lại cả archive ở mỗi `load_data()`, nên hai tiến trình nạp cùng lúc đọc phải file đang ghi dở ("pickle data was truncated", gặp khi chạy huấn luyện và đánh giá song song) |
| `doc/experiments/2026-12-08_vgg16_narrow/eval_int8.py` | `--check K`, `--json`; tỉ lệ số 0 của weight int8 và của input (theo MAC); float32 khi chính xác (mọi tổng riêng ≤ 2^24: số hạng × 128 × 128), nhanh gấp đôi, kết quả giống hệt float64; `--round-relu` (act_round cho các layer ReLU, cả trong tham chiếu testbench) |
| `test/cocotb_fpga/test_real_model.py` | `OPENEYE_VGG16_CHECKPOINT` (checkpoint khác cho `test_real_vgg16_narrow`, đổi sang đường dẫn tuyệt đối vì mô phỏng chạy ở thư mục khác) |

## 3. Kết quả

### 3.1 Độ chính xác (10.000 ảnh test; `eval/`, `eval_round/`, `eval_log.txt`, `eval_round_log.txt`)

Mỗi biến thể: mô hình numpy khớp tham chiếu testbench ở ảnh 0 (17 layer); psum quay vòng 20 bit cho cùng kết quả ở
100 % ảnh, lớn nhất 0,74 × 2^19 (`a90_os`). Weight 0: số 0 của weight int8 (gồm số 0 do lượng tử); input 0: số 0 ở
input các layer sau L0, theo số MAC. "Chip, act_round": cùng số học với làm tròn gần nhất ở các layer ReLU
(`eval_int8.py --round-relu`).

| Biến thể | Weight 0 | Input 0 (MAC) | Float | ORT int8 | Chip | Chip, act_round |
|---|---:|---:|---:|---:|---:|---:|
| base | 2,6 % | 50,0 % | 90,72 | 90,67 | 90,44 | 90,67 |
| w30_os | 30,0 % | 49,7 % | 89,85 | 89,96 | 89,26 | |
| w30_ft | 30,0 % | 49,9 % | 90,73 | 90,79 | 90,64 | |
| w50_os | 50,0 % | 48,4 % | 86,40 | 86,40 | 84,91 | |
| w50_ft | 50,0 % | 49,5 % | 90,68 | 90,54 | 90,57 | |
| w70_os | 70,0 % | 43,9 % | 46,26 | 46,09 | 40,94 | |
| w70_ft | 70,0 % | 49,1 % | 89,76 | 89,82 | 89,36 | 89,81 |
| w80_os | 80,0 % | 40,1 % | 17,34 | 17,18 | 17,16 | |
| w80_ft | 80,0 % | 49,2 % | 88,21 | 88,35 | 88,04 | |
| w90_os | 90,0 % | 34,7 % | 11,76 | 11,94 | 11,18 | |
| w90_ft | 90,0 % | 50,4 % | 84,35 | 84,28 | 83,77 | 84,35 |
| w95_os | 95,0 % | 31,1 % | 10,00 | 10,00 | 10,00 | |
| w95_ft | 95,0 % | 49,0 % | 73,69 | 68,80 | 67,15 | 68,88 |
| a60_os | 2,6 % | 63,6 % | 83,00 | 82,99 | 75,11 | 82,99 |
| a60_ft | 2,4 % | 67,2 % | 89,37 | 89,40 | 88,96 | 89,43 |
| a70_os | 2,6 % | 74,4 % | 14,90 | 14,81 | 11,67 | |
| a70_ft | 2,4 % | 71,3 % | 87,42 | 87,40 | 86,83 | 87,33 |
| a80_os | 2,6 % | 84,5 % | 10,33 | 10,33 | 10,08 | |
| a80_ft | 2,3 % | 75,2 % | 86,09 | 85,98 | 85,10 | 85,99 |
| a85_os | 2,6 % | 88,5 % | 10,08 | 10,03 | 10,01 | |
| a85_ft | 2,3 % | 77,4 % | 84,28 | 84,07 | 83,19 | 84,06 |
| a90_os | 2,6 % | 92,3 % | 10,01 | 10,00 | 10,00 | |
| a90_ft | 2,4 % | 80,3 % | 81,43 | 81,00 | 79,35 | 81,07 |
| w70a70_ft | 70,0 % | 73,4 % | 83,61 | 83,58 | 82,45 | 83,54 |
| w70a85_ft | 70,0 % | 78,8 % | 78,48 | 78,18 | 75,90 | |
| w90a70_ft | 90,0 % | 78,7 % | 58,02 | 57,98 | 51,35 | |
| w90a85_ft | 90,0 % | 87,0 % | 38,82 | 38,94 | 27,94 | 38,87 |

- Weight: fine-tune 3 epoch giữ trong 1 điểm tới 50 % (90,57 %), 70 %: −1,08, 80 %: −2,40, 90 %: −6,67, 95 %:
  −23,29 điểm (ở 95 % riêng bước lượng tử, một scale mỗi layer, đã mất 4,9 điểm: float 73,69, ORT 68,80). Không huấn
  luyện lại: 50 % mất 5,5 điểm, từ 70 % sập.
- Activation: ngưỡng không huấn luyện lại sập từ ≥ 70 % (sai lệch dồn qua 13 layer); fine-tune: 67–80 % số 0 thực đo,
  88,96 → 79,35 %. Ở mức cao số 0 đo được thấp hơn mục tiêu (mục tiêu trên giá trị float từng kênh, số đo là input sau
  pooling theo MAC); ở ≥ 60 % thì cao hơn (nhiều kênh vốn thưa hơn, ngưỡng 0).
- Tổ hợp mất nhiều hơn tổng từng phần với 3 epoch (w90a85: 27,94 %).
- w30 / w50 cao hơn gốc 0,1–0,2 điểm trên chip là nhiễu (`paired_compare.py`, `paired_compare.json`, 11/12): float bằng nhau (90,72 / 90,73 / 90,68); so từng ảnh trên chip w30 đúng hơn gốc ở 155 ảnh, kém ở 135 (w50: 178 / 165), McNemar z = 1,17 / 0,70 (không có ý nghĩa); phần chênh do làm tròn xuống (gốc mất 0,28 điểm khi lên chip, w30 0,09; gốc làm tròn gần nhất 90,67 %).
- **Làm tròn**: chip làm tròn xuống (floor) ở các layer ReLU, ONNX Runtime làm tròn gần nhất. Chênh lệch nhỏ ở model
  gốc (0,23 điểm) nhưng lớn khi nhiều activation sát 0: `a60_os` 7,9 điểm, `w90a85_ft` 10,9 điểm. Với `act_round`
  (bộ lượng tử cộng 2^(shift−1) trước khi dịch; RTL có ở mọi chế độ hàm kích hoạt, `onnx2model` chỉ bật cho Leaky ReLU /
  SiLU / hard-swish) chip bằng ORT int8 ở cả 12 biến thể đo. RTL: `run_round_relu.py` (module cocotb `round_relu_tb.py`
  bọc testbench, bật `activation_round` cho mọi layer ReLU, không sửa testbench) với `a85_ft`, Verilator, ảnh 0: **PASS,
  khớp từng bit ở 17 layer**, 832.767 chu kỳ.

### 3.2 Chu kỳ (RTL, Verilator, ảnh 0, profiler; `rtl/`, `rtl_log.txt`)

30 lần chạy (22 + 8 lần (0,1) ngày 11/12), tất cả PASS khớp từng bit với tham chiếu (mọi layer). Bỏ qua để tiết kiệm thời gian (máy quá tải, 10–25
phút mỗi lần chạy): w30, w80, a60, a85, w70a85, w90a70 và (0,0) của w90 / a85.

| Biến thể | (1,1) | so gốc | (1,0) | so gốc | (0,1) | so gốc | (0,0) | Lớp chip |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| base | 931.228 |  | 867.860 |  | 1.035.545 |  | 956.978 | 3 |
| w50_ft | 833.202 | −10,5 % | 869.390 | +0,2 % | 893.601 | −13,7 % |  | 3 |
| w70_ft | 783.556 | −15,9 % | 867.616 | 0 % | 824.989 | −20,3 % |  | 3 |
| w90_ft | 730.298 | −21,6 % | 857.525 | −1,2 % | 750.393 | −27,5 % |  | 3 |
| w95_ft | 719.047 | −22,8 % | 855.517 | −1,4 % | 732.021 | −29,3 % |  | 3 |
| a70_ft | 860.034 | −7,6 % | 796.679 | −8,2 % | 1.035.469 | 0 % |  | 3 |
| a80_ft | 842.377 | −9,5 % | 778.849 | −10,3 % | 1.035.641 | 0 % |  | 3 |
| a90_ft | 815.487 | −12,4 % | 751.967 | −13,4 % | 1.035.849 | 0 % |  | 3 |
| w70a70_ft | 749.205 | −19,5 % | 784.065 | −9,7 % |  |  |  | 3 |
| w90a85_ft | 714.783 | −23,2 % | 723.330 | −16,7 % |  |  | 956.978 | 4 |

- Weight 0 chỉ có ích ở (1,1) (cột CSC bỏ qua chúng, phần tính ngắn lại); ở (1,0) weight dense 8 bit nên gần như không
  đổi. (1,0) nhanh hơn với weight dày (gốc −6,8 %), từ khoảng 50 % weight bằng 0 thì (1,1) nhanh hơn.
- Activation 0 có ích ở cả hai chế độ, nhưng phần giảm (−8 … −13 %) nhỏ hơn tỉ lệ số 0: chỉ phần nhân của mỗi lượt
  ngắn lại, phần nạp weight / iact vào PE (98 chu kỳ mỗi lượt ở Conv) không đổi
  (`doc/experiments/2026-12-10_fsm_overlap.md`).
- (0,0) không dùng số 0: w90a85 ở (0,0) đúng bằng gốc (956.978 chu kỳ).
- (0,1) (activation dense, weight CSC; đo 11/12, IACT_SPARSITY_EN=0 WGHT_SPARSITY_EN=1, `rtl/*_01.json`, `rtl_variants.sh` nay nhận chế độ 01 và danh sách job): gốc 1.035.545 chu kỳ (+11,2 % so với (1,1), chậm nhất: không bỏ qua activation 0 mà vẫn trả luồng weight CSC dài); theo weight bằng 0 giảm mạnh nhất trong bốn chế độ (50 % −13,7 %, 70 % −20,3 %, 90 % −27,5 %, 95 % −29,3 %; 95 %: 732.021, gần (1,1) 719.047); theo activation bằng 0 không đổi (a70/a80/a90: 1.035.469 / 1.035.641 / 1.035.849). Cả 8 PASS, lớp 3.
- `w90a85_ft` cho lớp 4 (sai), đúng như mô hình numpy của biến thể này (độ chính xác 27,94 %); RTL khớp từng bit.

### 3.3 Kiểm chứng

- Unit test **817 pass** (813 + 4 test mới trong `test/test_cifar_vgg.py`, nay 13: `prune_masks` ×2 (đúng tỉ lệ, giữ
  đúng các |w| lớn nhất), `activation_shifts` (mỗi kênh ≥ mục tiêu), `fold_with_shifts` (cùng output)).
- `eval_int8.py` float32 = float64 (300 ảnh: cùng độ chính xác, cùng thống kê từng layer) và khớp tham chiếu.
- 30 lần chạy RTL (gồm 8 lần (0,1)) + 1 lần với act_round, tất cả PASS.

Báo cáo tuần 9: `doc/reports/2026-12-11_TienDo/BaoCao_TienDo_OpenEye_2026-12-11.docx` (sinh bằng
`tools/report/make_progress_report_2026-12-11.py`).
