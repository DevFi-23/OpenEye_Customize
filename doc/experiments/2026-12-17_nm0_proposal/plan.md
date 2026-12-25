# Kế hoạch triển khai N:M0 (giới hạn số weight khác 0 trong mỗi cột của PE): P0 và P1

Người viết: chủ dự án + Claude, 2026-12-19. Người thực hiện: dev được giao.
**Cập nhật 2026-12-21 (sau khi soát P0):** chủ dự án chốt D5 (giữ mặc định) và duyệt G0 với `nm50_ft`, `nm25_sr`
(mục 5, "Kết quả P0 và G0"); P1.5 / P1.6 đo chu kỳ trên hai checkpoint này thay vì `nm50_os` / `nm25_os`; thêm phép
thử phụ P0.7; bỏ cách chọn công thức trên 5.000 ảnh train (P0.4). P0.7 làm xong cùng ngày: P0 hoàn tất (kết quả ở
cuối mục P0.7).
Tài liệu gốc: `doc/reports/2026-12-17_DeXuat_NM0/DeXuat_NM0_OpenEye_2026-12-17.docx` (gọi tắt là **báo cáo**; số mục bên dưới
là số mục trong báo cáo). Số liệu gốc: `doc/experiments/2026-12-17_nm0_proposal/analysis.py` → `analysis.json`.

Kế hoạch này chỉ chi tiết **P0** (model) và **P1** (khối weight ngắn trên RTL hiện có). Cả hai **không sửa RTL** (`hdl/`).
P2–P4 sửa RTL: chỉ có khung ở mục 8, chưa làm khi chưa được chủ dự án duyệt.

---

## 1. Tóm tắt một trang

**Bài toán.** Khối weight của mỗi PE trong một lượt hiện luôn dài bằng dense (96 word ở VGG16-narrow), lấp phần dư bằng
`FILLER`. Số 0 trong weight vì vậy không làm ngắn DMA, bộ đệm, hay 98 chu kỳ gửi weight mỗi lượt. Đo được: 95 % weight
bằng 0 chỉ giảm 22,8 % chu kỳ, phần nạp weight giữ nguyên 149.580 chu kỳ (báo cáo mục 4.4).

**Ý tưởng.** Ràng buộc model sao cho mọi cột weight của PE mã hoá CSC vừa đúng W word:

```
số giá trị khác 0 trong cột + (1 nếu vị trí cuối cột bằng 0) ≤ 2W        (đúng khi M0 ≤ 16)
```

Mặt nạ 50 %: W = 4 (giữ ≤ 8 / 16). Mặt nạ 25 %: W = 2 (giữ ≤ 4 / 16). Rồi cho toolchain đặt độ dài khối bằng khối mã
hoá dài nhất của layer (phương án C) thay vì độ dài dense.

**Hai pha của kế hoạch này.**

| Pha | Làm gì | Ra gì | Cổng (phải đạt mới đi tiếp) |
|---|---|---|---|
| P0 | Mặt nạ theo cột + huấn luyện lại VGG16-narrow ở 50 % và 25 % | Checkpoint `nm50_*`, `nm25_*`; độ chính xác int8 trên 10.000 ảnh | G0: nhóm cột khớp mapper; 0 cột vi phạm sau lượng tử; độ chính xác đạt ngưỡng (mục 2) |
| P1 | Độ dài khối = khối mã hoá dài nhất, bật bằng `OPENEYE_WGHT_BLOCK=longest` (mặc định từ 2026-12-23, D9) | Đường toolchain mới + test; số chu kỳ đo trên RTL | G1: RTL khớp từng bit với khối ngắn; hồi quy không đổi khi tắt cờ; số chu kỳ đo được |

P1 **không cần chờ** P0 huấn luyện xong: để kiểm RTL khớp từng bit chỉ cần mặt nạ vừa chiếu (`--epochs 0`), không cần độ
chính xác. Xem thứ tự ở mục 9. Còn **số chu kỳ** (P1.6) thì đo trên checkpoint đã huấn luyện và đã duyệt ở G0 (`nm50_ft`,
`nm25_sr`, có từ 2026-12-20), vì activation của mạng chỉ chiếu khác mạng sẽ dùng.

**Ước lượng cần kiểm ở P1** (báo cáo mục 7.2, mô hình, chưa đo): một lượt kiểu L3 205 → 135 (50 %) / 113 (25 %) chu kỳ; cả
mạng ảnh 0 chế độ (1,1): 931.228 → ≈ 639.430 (−31 %) / ≈ 538.655 (−42 %).

---

## 2. Phạm vi và các quyết định mặc định

Các giá trị dưới đây là **mặc định đề xuất**. Mục có dấu ★ do chủ dự án chốt trước khi dev bắt đầu bước liên quan; nếu
chưa chốt thì dùng mặc định và ghi rõ trong tài liệu thí nghiệm.

| # | Vấn đề | Mặc định | Ghi chú |
|---|---|---|---|
| D1 | Model | VGG16-narrow CIFAR-10 (`models/cifar_vgg.py`), checkpoint gốc `doc/demo_notebooks/cifar10_vgg16_narrow_model.pth` | Không làm MNIST trong P0/P1 |
| D2 | Bản dựng phần cứng | `test_onnx_model_flow.PLATFORM`: CLUSTER_ROWS 2, CLUSTER_COLUMNS 2, NUM_GLB_PSUM 4, NUM_GLB_WGHT 3, chế độ (1,1) | Ở bản dựng này mọi conv có M0 = 16, K = 1 (conv 0–3), 2 (conv 4–6), 4 (conv 7–12) |
| D3 | Layer áp quy tắc | Conv 1–12 | Conv 0 (3 kênh, có kênh đệm) giữ dense; layer Dense cuối giữ dense (đường FC bỏ qua số 0 của weight) |
| D4 | Mật độ | 50 % (W = 4, ngân sách 8) và 25 % (W = 2, ngân sách 4) | |
| D5 ★ | Ngưỡng độ chính xác (chip int8, `hardware_exact_psum`, 10.000 ảnh) | **Chốt 2026-12-21 (Q0): giữ mặc định.** 50 %: giảm ≤ 0,5 điểm so với gốc (chip ≥ 90,17 %); 25 %: giảm ≤ 1,5 điểm (chip ≥ 89,17 %) | Gốc đo lại ở bước 0: 90,67 %. Tham chiếu không cấu trúc đo lại ở bước 0 (cùng toolchain, có `act_round`): w50_ft 90,49 %, w70_ft 89,81 %, w80_ft 88,26 % (bản 19/12 ghi 90,57 / 89,36 / 88,04 là số đo với toolchain cũ, làm tròn floor). Lý do giữ: ngưỡng đặt trước khi có kết quả; một lần đo trên 10.000 ảnh chỉ phân biệt được hai model chênh nhau hơn khoảng 0,4 điểm (khoảng tin cậy 95 % của hiệu, mục 5 "Kết quả P0 và G0"), nên không siết chặt hơn. Có dùng mức 25 % hay không quyết ở Q1, theo số chu kỳ đo được |
| D6 | Điểm số để chọn weight giữ lại | \|weight sau khi gộp BatchNorm\| = \|w · γ / √(var + ε)\| | Một cột trộn nhiều filter có hệ số BN khác nhau, nên so trên weight đã gộp (đúng với analysis.py) |
| D7 | Cách huấn luyện | 50 %: mặt nạ cố định, 3 epoch, lr 0,01 (giống w50_ft). 25 %: thử 3 cách (mục P0.4), lấy cách tốt nhất | Kết quả P0.5: 25 % lấy SR-STE (`nm25_sr`, 10 + 2 epoch, lr 0,02). P0.7 (2026-12-21): khoảng 0,97 trong 1,30 điểm lợi là do 12 epoch / lr 0,02; SR-STE thêm 0,33 [−0,17; +0,83], không phân biệt được với 0. Cho model khác: mặc định mặt nạ cố định với đủ epoch, SR-STE là lựa chọn thứ hai |
| D8 | Phương án C áp ở mức | Một độ dài khối cho cả layer | Với model theo quy tắc, mọi PE đều chạm cùng giới hạn nên mức layer là đủ |
| D9 ★ | Bật phương án C mặc định? | **Chốt 2026-12-23 (Q1): có.** (Đề xuất ban đầu: không, sau P1 vẫn tắt.) | Không đặt cờ = `longest`; tắt bằng `OPENEYE_WGHT_BLOCK=dense`. Tài liệu P1 mục 10 |
| D10 | Đổi nhãn filter, mặt nạ lồng nhau (báo cáo mục 6.4, 6.5) | Ngoài phạm vi P0/P1 (chỉ cần khi chạy trên bản dựng khác) | Làm sau, mục 8 |

---

## 3. Quy tắc làm việc (bắt buộc)

1. **Không sửa `hdl/`** trong P0/P1. Nếu RTL sai ở P1, dừng lại, ghi lại ca lỗi, báo chủ dự án. Bản sửa RTL cần duyệt.
2. **Không sửa `hdl/` khi một mô phỏng hoặc bản dựng Verilator đang đọc nó.**
3. **Không chạy song song hai lần chạy dùng chung thư mục tạm.** Thư mục là `test/.temp/<test id><OPENEYE_RUN_TAG>/`:
   - nhiều lần chạy `test_real_vgg16_narrow` song song → mỗi lần một `OPENEYE_RUN_TAG` khác nhau;
   - `tools/run_layers.py` tự đặt tag `_layer<n>` → **không** chạy hai `run_layers.py` cùng test id một lúc (ví dụ nm50 và
     nm25): chạy lần lượt.
4. Dừng tiến trình theo PID của chính mình; tránh `pkill -f` (có thể giết luôn shell đang chạy).
5. Đi theo đường Python sẵn có của dự án (`train_cifar.py` → checkpoint → `onnx2model` → `LayerParameters` →
   `DRAMContents` → stream). Không viết đường song song thay thế.
6. Mặc định của toolchain không được đổi: khi **không** đặt cờ mới, mọi stream phải giống hệt từng bit như hôm nay.
7. Git: làm thẳng trên `dev` (chủ dự án quyết 2026-12-19: không tạo nhánh riêng trên GitHub); mỗi bước một commit có
   thông điệp rõ. Push `dev` lên `origin` khi chủ dự án yêu cầu. **Không bao giờ push lên `upstream`.**
8. Mỗi thí nghiệm có tài liệu `doc/experiments/<YYYY-MM-DD>_nm0_p0.md` (và `_p1.md`) + thư mục cùng tên chứa script, log,
   JSON kết quả; thêm một dòng nhật ký vào `README_FI.md`. Checkpoint `.pth` không vào git (đã có trong `.gitignore`).
9. Mô phỏng: hồi quy và gỡ lỗi dùng Icarus (mặc định); mô hình lớn (VGG16-narrow) chạy bằng `OPENEYE_SIM=verilator`.
   Không đặt `OPENEYE_MEM` cho VGG16-narrow (bug #58, pooling, đang mở).

---

## 4. Bước 0: chuẩn bị (0,5 ngày)

**Điều kiện từ chủ dự án** (dev không tự làm):
- `dev` trên `origin` đã có (19/12): thay đổi `act_round` trong `src/open_eye/onnx2model.py` (làm tròn mọi Conv / Dense,
  commit `b5ffb03`), `doc/experiments/2026-12-17_nm0_proposal/` (analysis.py, analysis.json, plan.md này) và
  `doc/reports/2026-12-17_DeXuat_NM0/` (commit ngay sau `b5ffb03`). Dev lấy `dev` mới nhất.
- Giao cho dev file `doc/demo_notebooks/cifar10_vgg16_narrow_model.pth` và `doc/demo_notebooks/vgg16_narrow_sparsity/`
  (w50_ft, w70_ft, w80_ft, w90_ft). Các file này không có trong git. Nếu không có: huấn luyện lại
  `venv/bin/python models/train_cifar.py --arch vgg16_narrow --epochs 40` (khoảng 55 phút, CPU 6 luồng; độ chính xác có
  thể lệch chút so với 90,72 %; khi đó mọi so sánh dùng checkpoint mới).

**Việc của dev:**
1. `git checkout dev && git pull origin dev` (ban đầu kế hoạch tách nhánh `nm0`; từ 2026-12-19 làm thẳng trên `dev`)
2. Môi trường: `venv/` của dự án (torch, TensorFlow, onnx, onnxruntime, cocotb); Verilator 5.044 (README_FI mục 3c,
   biến `OPENEYE_VERILATOR`); CIFAR-10 trong `~/.keras/datasets` (tự tải lần đầu).
3. Unit test: `venv/bin/python -m pytest -q -p no:cacheprovider test/test_*.py` → **822 passed** (đo 19/12, trên cây
   làm việc có `act_round`).
4. Đo lại mốc độ chính xác với toolchain hiện tại (mỗi lệnh khoảng 7 phút):
   ```bash
   D=doc/experiments/<ngày>_nm0_p0; mkdir -p $D/eval
   venv/bin/python doc/experiments/2026-12-08_vgg16_narrow/eval_int8.py doc/demo_notebooks/cifar10_vgg16_narrow_model.pth 10000 --check 1 --json $D/eval/base.json
   for n in w50_ft w70_ft w80_ft; do venv/bin/python doc/experiments/2026-12-08_vgg16_narrow/eval_int8.py doc/demo_notebooks/vgg16_narrow_sparsity/$n.pth 10000 --check 1 --json $D/eval/$n.json; done
   ```
   Dự kiến `base`: float 90,72, ONNX Runtime 90,67, `hardware_exact_psum` 90,67 (như `doc/experiments/2026-12-11_act_round/eval_round.json`).

**Xong khi:** 822 unit test pass; 4 file `eval/*.json` có số; số của `base` được ghi vào tài liệu P0 làm mốc cho ngưỡng D5.

---

## 5. P0: mặt nạ theo cột và huấn luyện lại

### P0.1 Hình học nhóm cột (K, M0) của bản dựng — 1 ngày

**Mục tiêu.** Biết chính xác filter nào nằm chung một cột của PE ở bản dựng đích, và chứng minh công thức khớp mapper.

**Công thức** (báo cáo mục 6.1; analysis.py hàm `columns`): với K = `different_kernels_per_calculation`, M0 =
`used_psum_per_PE` của layer,

```
filter f = p · M0 · K + j · K + o      (p: lượt, o ∈ [0, K): nhóm trong lượt, j ∈ [0, M0): vị trí trong cột)
cột = (nhóm (p, o), kênh vào c, ky, kx); vị trí cuối của cột là j = M0 − 1
```

**Việc.**
1. Tạo `tools/nm0_geometry.py <checkpoint> --out <file.json>`. Dựng `LayerParameters` đúng như
   `doc/experiments/2026-12-08_vgg16_narrow/eval_int8.py::build` (đặt env theo `test_onnx_model_flow.PLATFORM`,
   `trained_models.load_trained` → `onnx2model.get_model` → `test_onnx_model_flow.build_layers`). Ghi ra JSON:
   `platform` (bản sao PLATFORM), và với mỗi layer Conv: `index` (thứ tự conv 0..12), `filters`, `channels`, `K`, `M0`,
   `passes` (`needed_wght_cycles`), `used_iact_per_PE`.
   Lý do tách ra file JSON: `train_cifar.py` không phải nạp TensorFlow / onnx; hình học chỉ phụ thuộc kiến trúc và bản dựng.
2. So với `analysis.json` mục `geometry["CR2 CC2 X4 Y3 (gốc)"]`: K = [1,1,1,1,2,2,2,4,4,4,4,4,4], M0 = 16 cho cả 13 conv.
3. Unit test `test/test_nm0_groups.py`: kiểm công thức với mapper thật.
   - Dựng LayerParameters của VGG16-narrow trên PLATFORM (như bước 1).
   - Tạo weight DRAM cho một conv có K = 1, một có K = 2, một có K = 4 (ví dụ conv 1, 5, 8). Layout DRAM là
     `[c][f][y][x]` (`src/open_eye/DRAM.py` khoảng dòng 217). Đặt giá trị = `f + 1` (≤ 64, vừa int8).
   - Với mỗi lượt weight và mỗi PE hoạt động (`computing_mx[cl_x][cl_y][router][0] == 1`), làm như
     `WghtStreamMapper.get_wght_stream`: `ConvWghtStreamMapper(params, lp, rep, weights, 0)`, đặt
     `mapper.layer_repetition = lượt`, gọi `write_dense_wght_data_storage(cl_x, cl_y, router)`, cắt thành cột như
     `ConvWghtStreamMapper.write_wght_data_storage` (`column_length`, `words_per_column`).
   - Kiểm: mỗi cột là dãy filter `[b, b + K, …, b + (M0−1)·K]` với `b mod (M0·K) < K`; tập các cột phủ mọi filter của layer.

**Xong khi:** `tools/nm0_geometry.py` sinh `geometry_base.json`; `test_nm0_groups.py` pass với K = 1, 2, 4. Nếu công thức
**không** khớp mapper: dừng, ghi lại thứ tự thật, báo chủ dự án (mọi số trong báo cáo dựa trên công thức này).

### P0.2 Module mặt nạ — 1 ngày

**Việc.** Tạo `models/nm0_mask.py` (chỉ torch + numpy, không TensorFlow). Chuyển từ `analysis.py` các hàm đã kiểm
(`columns`, `rule_mask`, `violations`):

| Hàm | Vào | Ra |
|---|---|---|
| `columns(w, K, M0)` | weight `[F, C, kh, kw]` | view `[nhóm, C, kh, kw, M0]` |
| `budget(density, M0)` | 0,5 / 0,25, 16 | 2W = 8 / 4 (W = density · M0 / 2, phải là số nguyên) |
| `project(score, K, M0, budget)` | điểm `[F, C, kh, kw]` | mặt nạ bool cùng hình: mỗi cột giữ vị trí cuối + `budget − 1` vị trí có điểm lớn nhất trong M0 − 1 vị trí còn lại |
| `violations(w, K, M0, budget)` | weight | tỉ lệ cột có `nnz + [w_last == 0] > budget` |
| `folded_score(conv, bn)` | `nn.Conv2d`, `nn.BatchNorm2d` | `\|w · γ / √(var + ε)\|` (D6) |

Ghi chú cho người viết:
- Lỗi rõ ràng nếu `F` không chia hết cho `M0 · K` (VGG16-narrow luôn chia hết; `check_full_passes` của toolchain cũng
  chặn trường hợp này).
- Hỗ trợ tham số `sub` (khối con, mặc định = M0) như `rule_mask` của analysis.py, để sau này dùng cho mặt nạ lồng nhau.

**Unit test `test/test_nm0_mask.py`:**
1. Weight ngẫu nhiên, K ∈ {1, 2, 4}, ngân sách 8 và 4: `violations(w * mask) == 0`.
2. Mỗi cột sau chiếu mã hoá vừa W word bằng **bộ mã hoá thật**:
   `ceil(len(open_eye.conv_wght_encoding.column_entries(col)) / 2) ≤ W`. Lấy giá trị nguyên ngẫu nhiên khác 0 cho phần giữ.
3. Vị trí cuối (j = M0 − 1) luôn được giữ; số vị trí giữ mỗi cột = ngân sách khi mọi weight khác 0.
4. Đối chiếu nguyên mẫu: trên conv 1–12 của checkpoint gốc, `project` cho đúng mặt nạ của `analysis.rule_mask`, và tỉ lệ
   tổng |w| giữ lại ≈ 77,5 % (50 %) / 47,2 % (25 %) (`analysis.json` mục `l1_kept`, `block16`). Test này cần checkpoint:
   `pytest.skip` khi không có file.

**Xong khi:** 4 nhóm test pass.

### P0.3 Tích hợp vào `models/train_cifar.py` — 2 ngày

**Tham số mới** (không dùng chung với `--prune`; báo lỗi nếu đặt cả hai):

| Tham số | Ý nghĩa | Mặc định |
|---|---|---|
| `--nm0 D` | mật độ 0,5 hoặc 0,25 | tắt |
| `--nm0-geometry FILE` | JSON của P0.1 | bắt buộc khi có `--nm0` |
| `--nm0-layers A-B` | chỉ số conv áp quy tắc | `1-12` |
| `--nm0-method fixed\|srste` | mặt nạ cố định / SR-STE | `fixed` |
| `--srste-decay λ` | hệ số kéo weight bị loại về 0 | `2e-4` (Zhou et al., ICLR 2021) |
| `--nm0-final-epochs N` | sau SR-STE: cố định mặt nạ, huấn luyện thêm N epoch | `2` |

**Việc.**
1. Đọc JSON hình học; kiểm `filters` và `channels` từng conv khớp model, nếu không thì báo lỗi.
2. **fixed:** sau khi nạp `--init`, tính điểm bằng `folded_score`, chiếu thành mặt nạ, nhân vào weight (của model có BN).
   Sau mỗi `optimizer.step()` nhân lại mặt nạ, như vòng lặp `--prune` hiện có (`for m, mask in zip(...)`). Gộp BN chỉ
   nhân theo từng filter nên số 0 vẫn là số 0 sau khi gộp.
3. **srste:** giữ weight dense làm tham số; khi tính forward dùng `w ⊙ M`, gradient đi thẳng về `w` (straight-through).
   Gợi ý cài đặt: một `torch.autograd.Function` (forward `w * mask`, backward trả nguyên gradient) dùng trong forward của
   conv, hoặc forward pre-hook. Trước `optimizer.step()` cộng `λ · (1 − M) ⊙ w` vào `w.grad`. Tính lại M từ điểm hiện tại
   sau mỗi bước (rẻ: khoảng 37.000 weight mỗi layer). Hết số epoch thì chiếu lần cuối, nhân mặt nạ vào weight, rồi chạy
   `--nm0-final-epochs` epoch với mặt nạ cố định.
   **Quan trọng:** checkpoint lưu ra phải có **đúng các khoá** như hôm nay (`features.N.weight`, …). Không để lọt buffer
   `mask` hay lớp bọc vào `state_dict`, nếu không `trained_models.load_trained` và `fold_batchnorm` sẽ hỏng.
4. Trước khi lưu: kiểm `violations == 0` trên weight đã gộp (`folded`) của mọi conv trong `--nm0-layers`; không đạt thì
   `raise`. Thêm vào checkpoint khoá `"nm0": {"density", "budget", "method", "layers", "geometry": <nội dung JSON>}`.
   Cập nhật docstring đầu file.
5. `--epochs 0` với `--nm0`: chỉ chiếu, không huấn luyện (dùng cho P1).

**Unit test** (thêm vào `test/test_cifar_vgg.py` hoặc file mới; dùng model nhỏ, CPU, không cần CIFAR thật):
- `fixed`: sau 2 bước tối ưu trên dữ liệu ngẫu nhiên, weight bị loại vẫn bằng 0, `violations == 0`.
- `srste`: gradient của weight bị loại khác 0 (chứng tỏ đi thẳng); sau bước cuối thì `violations == 0`.
- Khoá của checkpoint lưu ra giống checkpoint `--prune`.

**Xong khi:** test pass; `--nm0 0.5 --epochs 0` chạy trên checkpoint gốc ra file mà `eval_int8.py` đọc được.

### P0.4 Sinh các biến thể — chủ yếu thời gian máy (khoảng 1,5 giờ)

Script `doc/experiments/<ngày>_nm0_p0/make_variants.sh`, làm theo mẫu `doc/experiments/2026-12-10_sparsity_sweep/make_variants.sh`
(một tiến trình mỗi biến thể, chạy lần lượt, log vào `variants_log.txt`). Ra `doc/demo_notebooks/vgg16_narrow_nm0/<tên>.pth`.

| Tên | Lệnh (`--init` = checkpoint gốc, `--nm0-geometry geometry_base.json`) | Để làm gì | Thời gian |
|---|---|---|---|
| `nm50_os` | `--nm0 0.5 --epochs 0` | mức sau chiếu; dùng cho cổng khớp từng bit P1.5 | < 1 phút |
| `nm25_os` | `--nm0 0.25 --epochs 0` | như trên | < 1 phút |
| `nm50_ft` | `--nm0 0.5 --epochs 3 --lr 0.01` | ứng viên 50 % (cùng công thức với w50_ft) | ~4 phút |
| `nm25_ft` | `--nm0 0.25 --epochs 3 --lr 0.01` | 25 %, cách đơn giản nhất | ~4 phút |
| `nm25_g` | `--init nm50_ft.pth --nm0 0.25 --epochs 3 --lr 0.01` | 25 %, cắt hai nấc 50 → 25 | ~4 phút |
| `nm25_sr` | `--nm0 0.25 --nm0-method srste --epochs 10 --lr 0.02` | 25 %, SR-STE | ~18 phút |

Đối chứng (chỉ huấn luyện và đo độ chính xác, không dùng trên phần cứng) để biết cấu trúc tốn bao nhiêu độ chính xác:
- 2:4 dọc chiều filter = quy tắc với `sub = 4`, ngân sách 2 (mật độ 50 %): `nm50_sub4_ft`.
- 2:4 dọc chiều kênh vào C (kiểu tensor core của NVIDIA, báo cáo mục 3.7): cần thêm một hàm nhóm theo C trong
  `nm0_mask.py`; tên `c24_ft`. Có thể bỏ nếu thiếu thời gian (ghi rõ trong tài liệu).

Mức 25 % thử đúng 3 công thức, chọn trên tập test (P0.4 đã làm vậy). **Sửa 2026-12-21:** bản 19/12 ghi "thử nhiều hơn
3 công thức thì chọn trên 5.000 ảnh cuối của tập train". Cách này **không dùng được**: checkpoint gốc và mọi bản tinh
chỉnh đều huấn luyện trên đủ 50.000 ảnh train (`train_cifar.py` nạp `range(50000)`), nên 5.000 ảnh đó không phải dữ
liệu model chưa thấy. Thay bằng:
- công thức thêm sau G0 (ví dụ P0.7) là **phép thử phụ**: ghi trong tài liệu, trước khi chạy, rằng nó không thay
  checkpoint đã duyệt, dù kết quả thế nào;
- nếu sau này thật sự phải chọn giữa nhiều công thức thì huấn luyện lại từ đầu (cả checkpoint gốc) trên 45.000 ảnh, giữ
  5.000 ảnh còn lại làm tập kiểm định.

**Xong khi:** mọi checkpoint có trong `variants_log.txt` với dòng `saved ...`, và `violations == 0` (bước 4 của P0.3 đã chặn).

### P0.5 Đo độ chính xác và kiểm quy tắc sau lượng tử — khoảng 1 giờ máy + 0,5 ngày

1. `eval_variants.sh` theo mẫu của sweep: `eval_int8.py <ckpt> 10000 --check 1 --json $D/eval/<tên>.json` cho mọi biến
   thể (mỗi cái ~7 phút).
2. Script `doc/experiments/<ngày>_nm0_p0/check_int8_rule.py <ckpt>`: dựng như `eval_int8.build`, tạo `DRAMContents`,
   lấy `dram.weights[l]` (int8, layout `[c][f][y][x]`), chuyển về `[f][c][y][x]`, kiểm với `nm0_mask.violations` theo
   hình học. Phải ra **0 cột vi phạm** ở conv 1–12. Lý do kiểm: lượng tử chỉ biến số khác 0 thành 0, nên về lý thuyết không
   phá được quy tắc (nếu vị trí cuối thành 0 thì nnz giảm 1 và cộng 1, chi phí giữ nguyên). Script này xác nhận điều đó và
   bắt được mọi chỗ toolchain đổi thứ tự filter.
3. Bảng kết quả trong tài liệu P0: tên, % weight bằng 0 (conv 1–12 và toàn model), float, ONNX Runtime, chip
   (`hardware_exact_psum`), chênh so với `base`, so với mốc không cấu trúc cùng mật độ (50 % ↔ w50_ft; 25 % ↔ nằm giữa
   w70_ft và w80_ft).

**Cổng G0** (đủ cả ba):
- G0a: `test_nm0_groups.py` pass (P0.1).
- G0b: 0 cột vi phạm sau lượng tử cho mọi checkpoint `nm*`.
- G0c: `nm50_ft` đạt ngưỡng D5 cho 50 %; công thức 25 % tốt nhất đạt ngưỡng cho 25 %.

**Nếu G0c trượt:**
- 50 % trượt: thử `--epochs 6`, rồi `--lr 0.02`. Vẫn trượt thì dừng, báo cáo.
- 25 % trượt: ghi lại cả ba công thức, báo chủ dự án. Có thể đi tiếp P1 / P2 chỉ với 50 %.

### P0.6 Tài liệu và commit — 0,5 ngày

`doc/experiments/<ngày>_nm0_p0.md`: mục tiêu, lệnh đã chạy, bảng P0.5, thời gian chạy, quyết định. Một dòng vào
`README_FI.md`. Commit: `nm0_mask.py`, `train_cifar.py`, `tools/nm0_geometry.py`, các test, script và JSON trong thư mục
thí nghiệm (không commit `.pth`).

### Kết quả P0 và G0 (chủ dự án duyệt 2026-12-21)

Dev làm P0.1–P0.6 ngày 19–21/12 (commit `ab634af` … `bc5168f`, tài liệu `doc/experiments/2026-12-19_nm0_p0.md`).
Không có thay đổi nào trong `hdl/` hay `src/`.

| Cổng | Kết quả |
|---|---|
| G0a | `test_nm0_groups.py` 21 / 21; toàn bộ unit test **907 passed** (chạy lại 21/12, 87 s) |
| G0b | 0 cột vi phạm sau lượng tử ở cả 7 checkpoint `nm*`; theo bộ mã hoá thật, cột dài nhất đúng W word (4 / 2) |
| G0c (D5 đã chốt) | `nm50_ft` chip **90,43 %** ≥ 90,17; `nm25_sr` chip **89,76 %** ≥ 89,17 |

**Kiểm độc lập** (soát 21/12, script và kết quả trong `doc/experiments/2026-12-17_nm0_proposal/g0_review_2026-12-21/`):
- `indep_check.py`: lấy K, M0 từ `analysis.json` (không qua `geometry_base.json` của P0.1), viết lại riêng cách nhóm
  cột và cách tính chi phí. Cả 6 checkpoint `nm*` (`_os`, `_ft`, `_g`, `_sr`): 0 cột vượt ngân sách, cột dài nhất 4 / 2
  word với int8 xấp xỉ (một thang lượng tử mỗi tensor), conv 0 và Dense vẫn dense (`indep_check.txt`).
- `preds.py`: đo lại độ chính xác chip trên 10.000 ảnh bằng một lần chạy riêng: base 90,67, `nm50_ft` 90,43, `nm25_sr`
  89,76, `nm25_ft` 88,46, `nm25_g` 88,76, `w50_ft` 90,49, `w70_ft` 89,81. Khớp từng số với `eval/*.json` của dev
  (`preds_log.txt`).
- `paired.py`: so từng cặp trên cùng 10.000 ảnh (`paired.json`):

| So sánh (chip) | Chênh (điểm) | Khoảng tin cậy 95 % | z (McNemar) | Đọc |
|---|---|---|---|---|
| `nm50_ft` − base | −0,24 | [−0,62; +0,14] | −1,2 | không phân biệt được với gốc |
| `nm50_ft` − `w50_ft` | −0,06 | [−0,40; +0,28] | −0,3 | quy tắc cột ≈ không cấu trúc ở 50 % |
| `nm25_sr` − base | −0,91 | [−1,40; −0,42] | −3,6 | giảm thật, cận dưới vẫn trên ngưỡng −1,5 |
| `nm25_sr` − `nm25_ft` | +1,30 | [+0,77; +1,83] | +4,8 | hơn thật |
| `nm25_sr` − `nm25_g` | +1,00 | [+0,47; +1,53] | +3,7 | hơn thật |
| `nm25_g` − `nm25_ft` | +0,30 | [−0,14; +0,74] | +1,3 | không phân biệt được |
| `nm25_sr` − `w70_ft` | −0,05 | [−0,56; +0,46] | −0,2 | 75 % số 0 theo cột ≈ 70 % không cấu trúc |

Chọn `nm25_sr` trên tập test không làm lệch kết luận: nó hơn hai công thức kia xa hơn nhiều so với mức nhiễu.

**Checkpoint dùng tiếp:**
- `nm50_ft` (50 %) và `nm25_sr` (25 %): số chu kỳ ở P1.6, ứng viên cho Q1; chạy thêm ở cổng khớp từng bit P1.5.
- `nm50_os`, `nm25_os`: chỉ cho cổng khớp từng bit P1.5 (không dùng cho số chu kỳ, xem P1.6).

**Dev sửa trong tài liệu P0** (xong 2026-12-21, mục 0.2 và 6.4 của tài liệu P0)**:** hai câu "25 %: cần SR-STE (12 epoch)" (mục 0) và "Cách 3 epoch đơn giản (`nm25_ft`,
`nm25_g`) không đủ" (mục 6.4) chưa được chứng minh: phần lợi có thể do số epoch / lr. Viết lại thành: "SR-STE (12 epoch, lr 0,02) hơn mặt nạ cố định 3 epoch (lr 0,01) 1,3 điểm;
chưa tách được phần lợi do SR-STE hay do số epoch / lr (P0.7)".

### P0.7 Phép thử phụ `nm25_ft12` (tuỳ chọn, không chặn P1) — 0,25 ngày + khoảng 45 phút máy

**Mục tiêu.** `nm25_sr` khác `nm25_ft` ở ba chỗ: cách giữ mặt nạ (SR-STE / cố định), số epoch (12 / 3) và lr đỉnh
(0,02 / 0,01). Thời gian mỗi epoch như nhau (khoảng 2,4 phút), nên SR-STE tốn hơn chỉ vì chạy nhiều epoch hơn. Phép thử
này cho biết mức 25 % cần SR-STE hay chỉ cần huấn luyện lâu hơn với mặt nạ cố định. Kết quả dùng để chọn cách huấn
luyện cho model khác và cho mức thưa cao hơn.

**Ghi vào tài liệu P0 trước khi chạy:** `nm25_ft12` là phép thử phụ, **không** thay `nm25_sr` cho P1, dù kết quả thế
nào (P0.4: không có tập kiểm định riêng).

**Việc.**
1. Thêm vào `make_variants.sh`, ngay trước dòng `echo "== done ..."` (checkpoint đã có thì script bỏ qua), rồi chạy lại
   script:
   ```bash
   one nm25_ft12 $BASE --nm0 0.25 --epochs 12 --lr 0.02
   ```
   Cùng seed 0, cùng lịch lr one-cycle trải trên 12 epoch như `nm25_sr` (10 epoch SR-STE + 2 epoch cố định); chỉ khác
   cách giữ mặt nạ.
2. `bash doc/experiments/2026-12-19_nm0_p0/eval_variants.sh nm25_ft12` (ra `eval/nm25_ft12.json`);
   `check_variants.py` và `check_int8_rule.py` với đối số `doc/demo_notebooks/vgg16_narrow_nm0/nm25_ft12.pth`: 0 cột vi
   phạm.
3. So từng ảnh với `nm25_sr` bằng script của mục trên:
   ```bash
   P=<thư mục tạm>; R=doc/experiments/2026-12-17_nm0_proposal/g0_review_2026-12-21
   for n in nm25_sr nm25_ft12; do OMP_NUM_THREADS=3 venv/bin/python $R/preds.py doc/demo_notebooks/vgg16_narrow_nm0/$n.pth $P/$n; done
   venv/bin/python $R/paired.py $P nm25_sr:nm25_ft12 nm25_ft12:nm25_ft
   ```

**Đọc kết quả** (khoảng tin cậy 95 % của hiệu `nm25_sr − nm25_ft12`):
- chứa 0 (thường khi `nm25_ft12` nằm trong khoảng ±0,4 điểm quanh 89,76): phần lợi chủ yếu do số epoch / lr; mặt nạ cố
  định đủ cho 25 % nếu huấn luyện đủ lâu;
- dương, không chứa 0 (ví dụ `nm25_ft12` thấp hơn khoảng 1 điểm): SR-STE thật sự giúp;
- âm, không chứa 0 (`nm25_ft12` tốt hơn): ghi lại và báo chủ dự án ở Q1; P1 vẫn dùng `nm25_sr` (đã ghi trước).

**Thời gian và quy tắc chạy:** huấn luyện khoảng 30 phút (12 epoch × 95–168 s), đo khoảng 15 phút. Chạy khi máy rảnh,
không cùng lúc với các lần chạy Verilator của P1.5 (tranh CPU, số thời gian sai lệch).

**Xong khi:** `eval/nm25_ft12.json`, kết quả `paired.py`, một mục trong tài liệu P0, và câu về SR-STE (mục trên) sửa
theo kết quả.

**Kết quả (xong 2026-12-21, tài liệu P0 mục 7).** Ghi trước khi chạy (16:19:48), huấn luyện 19 phút (16:19:51 → 16:38:50).
`nm25_ft12`: float 89,62 %, chip **89,43 %**, 0 cột vi phạm (float, int8, kiểm độc lập).

| So sánh (chip, cùng 10.000 ảnh) | Chênh | Khoảng tin cậy 95 % |
|---|---|---|
| `nm25_sr` − `nm25_ft12` (do SR-STE) | +0,33 | [−0,17; +0,83] |
| `nm25_ft12` − `nm25_ft` (do 12 epoch / lr 0,02) | +0,97 | [+0,51; +1,43] |

Khoảng tin cậy của hiệu do SR-STE chứa 0, nên theo cách đọc đã ghi: phần lợi chủ yếu do số epoch / lr, mặt nạ cố định
đủ cho 25 % nếu huấn luyện đủ lâu. SR-STE có đổi 23,2 % vị trí giữ lại, nhưng lợi ích của nó, nếu có, không quá khoảng
0,8 điểm. `nm25_ft12` cũng đạt ngưỡng D5 (89,43 ≥ 89,17); P1 vẫn dùng `nm25_sr` như đã ghi trước. Giới hạn: một seed,
một model, một mức thưa.

---

## 6. P1: khối weight dài bằng khối mã hoá dài nhất (phương án C), không sửa RTL

### Đọc trước (0,5 ngày)
- `src/open_eye/conv_wght_encoding.py` (docstring: cách mã hoá cột, `FILLER`, ô kết thúc cột, ô đệm).
- `src/open_eye/layer_parameters.py::wght_words_per_pe` (dòng 164): hôm nay trả `ceil(used_wght_per_PE / PARALLEL_MACS)`
  cho weight CSC, tức độ dài dense.
- Ba nơi dùng giá trị đó:
  - thanh ghi trạng thái `used_wght_per_PE` (`conv_mapper.py` khoảng dòng 203);
  - `trans_cycles_wght` (`LayerParameters.calculate_transmission_cycles`, dòng 1517), dùng cho thanh ghi và
    `check_wght_buffer`;
  - `ConvWghtStreamMapper.pe_words` → `block_words` của `encode_columns` (`wght_stream_mapper.py` khoảng dòng 615–661).
- Luồng sinh stream: `test/cocotb_fpga/OpenEye_FPGA_tb.py` (khoảng dòng 598) gọi `test_utils_main.write_stream`. Hàm này
  sinh stream của từng `layer_repetition` trong **tiến trình con**. Vì vậy giá trị khối phải được tính ở tiến trình cha,
  trước khi tách tiến trình.
- `doc/experiments/2026-10-24_bug22_weight_encoding.md`: các lỗi cũ quanh mã hoá cột.
- Rủi ro đã ghi (báo cáo mục 9): RTL chưa từng chạy với khối CSC ngắn hơn khối dense ở cùng hình dạng layer; điểm nghi ngờ
  là PE và chỗ tua lại địa chỉ đọc giữa các lượt.

### P1.1 Tách hàm, không đổi hành vi — 0,5 ngày
1. `conv_wght_encoding.py`: thêm `encoded_words(columns, parallel_macs)` = số word của các cột đã mã hoá (kể cả ô đệm),
   **chưa** cộng FILLER; viết lại `encode_columns` để dùng nó.
2. `ConvWghtStreamMapper`: tách đoạn tạo `columns` trong `write_wght_data_storage` thành
   `pe_columns(cl_x, cl_y, router)`; `write_wght_data_storage` gọi lại hàm này.

**Xong khi:** toàn bộ unit test pass (907 sau P0, đo 21/12), và stream của 3 layer bất kỳ (ví dụ conv 1, 5, 8 của
VGG16-narrow) giống hệt từng word trước và sau khi tách (so bằng test hoặc bằng script).

### P1.2 Tính khối dài nhất — 1 ngày
Thêm `longest_wght_block(params, layer_params, weights)` (trong `wght_stream_mapper.py`): đi đúng các vòng của
`get_wght_stream` (mọi lượt weight `range(needed_wght_transmissions)` × mọi PE hoạt động), với mỗi PE gọi
`encoded_words(pe_columns(...))`, trả về giá trị lớn nhất.
- Kiểm bằng unit test rằng kết quả giống nhau với mọi giá trị ban đầu của `layer_repetition` (trong `get_wght_stream`,
  vòng lặp ghi đè `self.layer_repetition`, nên mọi stream của một layer có cùng weight; test giữ cho giả định này đúng).
- Kết quả phải ≤ độ dài dense. Nếu lớn hơn thì là lỗi (bộ mã hoá vốn đã từ chối trường hợp này).

### P1.3 Nối vào toolchain sau cờ `OPENEYE_WGHT_BLOCK=longest` — 1 ngày
1. `wght_words_per_pe`: nếu weight CSC (nhánh `WGHT_SPARSITY_EN` hiện có) **và** `layer_params` có thuộc tính
   `wght_block_words` thì trả về giá trị đó (`assert` ≤ độ dài dense). Không thì giữ như cũ. Nhánh dense (bug #48) không đổi.
2. `test_utils_main.write_stream` (tiến trình cha, trước `run_jobs_bounded`): nếu cờ bật, layer là Conv (không phải
   Depthwise / Dense / GEMM / Pooling) và weight của layer là CSC (theo `params` của layer: lưu ý `layer_views` của chế độ
   runtime), thì đặt `layer_params.wght_block_words = longest_wght_block(...)` rồi gọi lại
   `layer_params.calculate_transmission_cycles(params)` để `trans_cycles_wght` khớp. (Sửa 2026-12-21 khi làm: chỉ tính
   lại phần weight, `calculate_wght_transmission_cycles`, vì gọi lại cả hàm sẽ đặt lại `trans_cycles_psum` mà
   `set_bias_per_filter` đã chỉnh; tài liệu P1 mục 5.1.)
3. `grep -rn "trans_cycles_wght\|wght_words_per_pe\|used_wght_per_PE" src/ test/ tools/` và liệt kê mọi nơi đọc các giá
   trị này **trước** `write_stream` (ví dụ kiểm tra DMA, profiler, mô hình bộ nhớ). Nơi nào cần giá trị mới thì sửa cho
   đọc giá trị mới. Ghi danh sách vào tài liệu P1.
4. Ghi log một dòng mỗi layer khi cờ bật: `layer n: weight block <khối> of <dense> words`.

### P1.4 Unit test `test/test_wght_block.py` — 1 ngày
1. `encoded_words` = độ dài phần trước FILLER của `encode_columns`, trên cột ngẫu nhiên (có cột toàn 0, cột chỉ có vị trí
   cuối khác 0, cột có vị trí cuối bằng 0).
2. Layer không có weight 0: cờ bật → khối = độ dài dense; stream giống hệt khi cờ tắt. **Trừ conv 0** (sửa 2026-12-21,
   tài liệu P1 mục 3.2): 3 kênh đệm thành 4 (#45), 3 trong 12 cột mỗi PE toàn 0 và chỉ cần 1 word, nên khối = 75 / 96
   ngay cả khi không có weight 0; dùng conv 1–12 cho ý này. (2026-12-22: số 75 chỉ đúng trên đường Python không đệm;
   testbench đặt weight kênh đệm = 1, `channel_pad.fill_padding_channels`, nên trên chip conv 0 vẫn 96, tài liệu P1
   mục 7.3. Ý này của unit test vẫn đúng.)
3. Layer có weight chiếu theo quy tắc 50 % / 25 % (dùng `nm0_mask.project` trên weight ngẫu nhiên khác 0): khối =
   `used_iact_per_PE × W` (12 × 4 = 48, 12 × 2 = 24 ở VGG16-narrow).
4. Cờ tắt: `wght_words_per_pe` và stream không đổi, kể cả khi có weight 0.
5. `trans_cycles_wght` sau khi tính lại = `needed_wght_transmissions × khối × ceil(NUM_GLB_WGHT · Clusters · WGHT_Trans_Bitwidth / DMA_BITWIDTH)`.
6. Chế độ (1,0) (`WGHT_SPARSITY_EN=0`): cờ không có tác dụng.

**Xong khi:** test mới pass; tổng unit test = 907 (sau P0) + số test mới, tất cả pass.

(2026-12-21: xong. Ý 3, 4, 5, 6 có test từ P1.2 / P1.3, ý 1 và 2 thêm ở P1.4; `test/test_wght_block.py` 38 test, unit
test 949 pass. Tài liệu P1 mục 6.)

### P1.5 Cổng RTL khớp từng bit — chủ yếu thời gian máy

Checkpoint dùng cho cổng (trừ `nm50_ft`, `nm25_sr`, không cần độ chính xác cao):

| Checkpoint | Vì sao |
|---|---|
| `nm50_os`, `nm25_os` | khối đều, đầy đến giới hạn (48 / 24 word) |
| `nm50_ft`, `nm25_sr` (đã duyệt ở G0; thêm 2026-12-21) | cũng đầy đến giới hạn, với activation thật của model sẽ dùng; số chu kỳ của P1.6 lấy từ hai checkpoint này |
| `edge50`, `edge25` (tạo mới, xem dưới) | mỗi cột có đúng `ngân sách − 1` giá trị khác 0 và vị trí cuối bằng 0 (cần ô kết thúc cột, chạm đúng giới hạn), khoảng 10 % cột toàn 0 |
| `w80_ft` (đã có, không cấu trúc) | khối mỗi PE dài ngắn khác nhau, nhiều FILLER |
| `base` (gốc) | cờ bật: khối = dense ở mọi conv (trong testbench weight kênh đệm conv 0 = 1, nên conv 0 cũng 96; tài liệu P1 mục 7.3), số chu kỳ cả mạng phải **bằng hệt** khi tắt cờ |

`edge50` / `edge25`: script `doc/experiments/<ngày>_nm0_p1/make_edge.py` chép checkpoint gốc, áp mặt nạ biên lên
`model_state_dict` (weight đã gộp, thứ mà `load_trained` đọc) **và** lên `bn_state_dict`, lưu cùng định dạng. Độ chính xác
không quan trọng, chỉ cần kiểm số liệu chip khớp tham chiếu.

**Chạy (mỗi lệnh một tag riêng; tối đa khoảng 6 lần chạy cùng lúc):**
```bash
for n in nm50_os nm25_os nm50_ft nm25_sr edge50 edge25 w80_ft base; do for img in 0 1; do
  OPENEYE_WGHT_BLOCK=longest OPENEYE_SIM=verilator OPENEYE_PROFILE=1 OPENEYE_RUN_TAG=_p1_${n}_on_${img} \
  OPENEYE_VGG16_CHECKPOINT=<đường dẫn .pth của $n> \
  venv/bin/python -m pytest -q -p no:cacheprovider "test/cocotb_fpga/test_real_model.py::test_real_vgg16_narrow[$img]"
done; done
```
(Làm thành script theo mẫu `doc/experiments/2026-12-10_sparsity_sweep/rtl_variants.sh`, chạy tối đa 6 lần cùng lúc. Tag
phải khác nhau giữa các lần chạy song song, nên tag có cả `$img`. Mỗi ảnh khoảng 5,5 phút nếu chạy riêng, khoảng 23 phút
khi 6 lần chạy song song. Chép `profile.json` trong thư mục tạm ra thư mục thí nghiệm.)

Chạy thêm **cờ tắt**, ảnh 0, cho `nm50_ft` và `nm25_sr` (tag `_p1_${n}_off_0`), để có số chu kỳ cùng model với khối
dense. Tổng cộng 16 + 2 = 18 lần chạy, khoảng 1,2 giờ khi 6 lần song song. (Bản 19/12 chạy cờ tắt cho `nm50_os`,
`nm25_os`; đổi 2026-12-21, lý do ở P1.6.)

Khi một layer sai: chạy lại riêng layer đó
`OPENEYE_WGHT_BLOCK=longest OPENEYE_SIM=verilator OPENEYE_LAYER_ONLY=<n> ... test_real_vgg16_narrow[0]`, hoặc
`tools/run_layers.py` (lần lượt, không song song hai checkpoint, quy tắc 3). Ghi lại layer, PE, lượt đầu tiên sai. **Không
sửa RTL**; báo chủ dự án.

**Hồi quy:**
1. Cờ tắt: bộ hồi quy 287 test (danh sách 24 file trong hàm `regression` của `doc/experiments/2026-12-07_bug27/verify.sh`,
   Icarus, `xargs -P 6`, **không** đặt `OPENEYE_SKIP_FC_WRITE_CHECK`) → 287 / 287 PASS. Khoảng 3–4 giờ.
2. Cờ bật: cùng bộ → tất cả PASS. Những ca có weight 0 (`USE_SPARSE_WGHTS=1` của testbench, `OPENEYE_WGHT_ZERO_FRACTION`,
   `src/open_eye/DRAM.py`) sẽ chạy với khối ngắn, nên đây là phép thử rộng cho P1. (2026-12-22: sai. 24 file đều đặt
   `USE_SPARSE_WGHTS=0`, không file nào đặt `OPENEYE_WGHT_ZERO_FRACTION`, và `DRAMContents` thay số 0 ngẫu nhiên bằng ±1;
   243 / 244 layer conv có khối = dense, chỉ 1 layer 95 / 96. Bộ này chỉ chứng minh cờ bật không làm hỏng gì; khối ngắn
   được thử ở các lần chạy VGG16-narrow. Đã chạy thêm cùng bộ với cờ bật + `OPENEYE_WGHT_ZERO_FRACTION=0.5`: 289 pass +
   2 bỏ qua / 291, 159 / 244 layer conv có khối ngắn, trên mọi nền tảng của bộ. Tài liệu P1 mục 7.6.)
3. 12 ca mốc chu kỳ, cờ tắt:
   `OPENEYE_SIM=verilator venv/bin/python tools/run_profile.py --jobs 4 --compare doc/perf/baseline_2026-11-18` → không
   đổi chu kỳ nào.

**Cổng G1** (đủ cả bốn):
- G1a: mọi lần chạy VGG16-narrow ở trên PASS (17 layer khớp từng bit, nhãn đúng với tham chiếu).
- G1b: `base` cờ bật = cờ tắt, đúng từng chu kỳ trên cả mạng. (2026-12-21 từng sửa thành "conv 1–12, conv 0 ít chu kỳ
  hơn" theo đường Python; 2026-12-22 trả lại bản 19/12: testbench đệm conv 0 bằng weight 1 nên conv 0 cũng không đổi,
  tài liệu P1 mục 7.3.)
- G1c: hồi quy cờ tắt tất cả PASS (287 test ngày 2026-12-07; 291 ngày 2026-12-22, trong đó 2 test VGG16 bỏ qua trên
  Icarus), cờ bật tất cả PASS; 12 ca mốc không đổi.
- G1d: unit test pass.

(2026-12-22: **G1 đạt cả bốn**, tài liệu P1 mục 7. G1a 20 / 20 lần chạy PASS; G1b 170 / 170 giá trị profile bằng hệt;
G1c hồi quy cờ tắt và cờ bật 289 pass + 2 bỏ qua / 291 (thêm: cờ bật + một nửa weight conv bằng 0, cũng 289 + 2, 159 / 244
layer có khối ngắn), 12 ca mốc không đổi; G1d 949 pass.)

### P1.6 Đo và so với ước lượng — 0,5 ngày
Từ `profile.json` (ảnh 0, chế độ (1,1)), lập bảng cho `base`, `nm50_ft`, `nm25_sr` (cờ tắt / bật):
- tổng chu kỳ; các pha `compute`, `load_wght`, `convert_iact`, `writeback`, `pooling`;
- **mức giảm của phương án C trên cùng một model** = cờ tắt − cờ bật. Đây là số chính để kết luận: nó không lẫn ảnh
  hưởng của activation khác nhau giữa các model;
- chu kỳ một lượt của conv 3 (L3), so với ước lượng 205 → 135 / 113;
- tổng chu kỳ so với ước lượng ≈ 639.430 / ≈ 538.655. Ước lượng tính trên activation của `base`; activation của hai
  checkpoint đã huấn luyện gần như vậy (số 0 theo MAC, `eval/<tên>.json` → `act_zero_fraction_mac`: base 48,97 %,
  `nm50_ft` 48,58 %, `nm25_sr` 47,23 %), nên so được. (Ghi chú 2026-12-21 "tách phần conv 0" bỏ đi 2026-12-22: trong
  testbench conv 0 không ngắn đi, tài liệu P1 mục 7.3.)

**Vì sao không đo trên `nm50_os` / `nm25_os`** (đổi 2026-12-21): mạng chỉ chiếu có activation khác hẳn mạng đã huấn
luyện (số 0 theo MAC: `nm50_os` 45,88 %, `nm25_os` 36,95 %), mà pha compute bỏ qua activation 0. Đo trên chúng thì
compute dài hơn thật, số chu kỳ không đại diện cho model sẽ dùng. Hai checkpoint này vẫn là ca của cổng khớp từng bit
(P1.5); số chu kỳ cờ bật của chúng (có sẵn từ P1.5) chỉ ghi kèm, không dùng để kết luận.

Nếu số đo chỉ được dưới một nửa mức giảm ước lượng thì phân tích vì sao (pha nào không co) trước khi đề xuất P2.

(2026-12-22: **P1.6 xong**, tài liệu P1 mục 8. Ảnh 0, chế độ (1,1):

- Phương án C trên cùng model: `nm50_ft` 806.724 → 645.971 (**−19,9 %**), `nm25_sr` 743.349 → 546.281 (**−26,5 %**).
  Nạp weight −50 / −75 % ở conv 1–12; compute −15,6 đến −18,8 % mỗi conv.
- So với `base` (934.170): −30,9 % / −41,5 %, ước lượng −31,3 % / −42,2 %. Đạt 98,5 % mức giảm ước lượng (ước lượng đã
  quy về `base` hôm nay).
- Một lượt L3, cùng cách đo với 205: 204,6 → 136,7 / 114,8. Lượt thật (bỏ lượt cuối, kéo tới hết writeback):
  196,5 → 128,6 / 106,7.
- Phần gửi iact (72) thành giới hạn dưới của lượt khi bật cờ. Vì vậy cờ bớt cùng ~24 chu kỳ mỗi lượt ở 50 % và 25 %.
  Mức 25 % chỉ hơn nhờ MAC ngắn hơn và nạp weight ít hơn.)

### P1.7 Tài liệu và commit — 0,5 ngày
`doc/experiments/<ngày>_nm0_p1.md`: những gì đã sửa (file, hàm), danh sách nơi đọc `trans_cycles_wght` (P1.3 bước 3), bảng
G1, bảng P1.6, các ca lỗi nếu có. Một dòng vào `README_FI.md`. Commit theo từng bước P1.1 → P1.4, thêm một commit cho
script và kết quả.

(2026-12-22: **P1.7 xong, P1 hoàn tất**, tài liệu P1 mục 9: thay đổi theo file / hàm, cách dùng cờ, bảng G1, bảng P1.6,
6 lỗi và phát hiện (không có lỗi RTL mới), commit từng bước `c3174a5` → `17f5469`, số liệu cho Q1. Unit test 949 passed.)

---

## 7. Bảng cổng và điểm quyết định

| Điểm | Khi nào | Ai quyết | Nội dung |
|---|---|---|---|
| Q0 | Trước P0 | Chủ dự án | Chốt D5 (ngưỡng độ chính xác); commit cây làm việc (bước 0). **Xong 2026-12-21:** D5 giữ mặc định (chip ≥ 90,17 % / ≥ 89,17 %) |
| G0 | Cuối P0 | Dev đo, chủ dự án duyệt | Nhóm cột đúng; 0 vi phạm; độ chính xác 50 % / 25 %. **Duyệt 2026-12-21:** `nm50_ft` 90,43 %, `nm25_sr` 89,76 % (mục 5, "Kết quả P0 và G0") |
| G1 | Cuối P1 | Dev đo, chủ dự án duyệt | RTL khớp từng bit với khối ngắn; hồi quy; số chu kỳ |
| Q1 | Sau G1 | Chủ dự án | Bật phương án C mặc định (D9)? **Có, 2026-12-23.** Chỉ 50 % hay cả 25 %? **Cả hai, 2026-12-23:** mọi mô phỏng và phép thử đánh giá chạy trên `nm50_ft` và `nm25_sr`. Làm P2 (sửa RTL)? **Có, 2026-12-23:** phương án PA2, làm hai chặng, dừng báo số đo sau chặng 1 (`doc/experiments/2026-12-23_p2_design.md`). Kết quả P0.7: mặt nạ cố định 12 epoch ≈ SR-STE (chênh 0,33 điểm, không phân biệt được) |

---

## 8. Sau P1 (khung, chưa làm, cần duyệt sửa RTL)

| Pha | Việc | Cần trước khi làm |
|---|---|---|
| P2 | Đệm đôi SPad iact, để gửi activation lượt sau chồng lên MAC lượt trước (báo cáo mục 7.2: một lượt L3 → 113 / 72; tính lại 2026-12-23 từ số đo: 105,4 / 84,6, vì báo cáo bỏ sót việc đọc psum) | Thiết kế RTL (module, FSM, tài nguyên): **duyệt 2026-12-23 (PA2, làm hai chặng)**, `doc/experiments/2026-12-23_p2_design.md`; chặng 1 (PA1) đã làm và đo, `doc/experiments/2026-12-23_p2_pa1.md`: cả mạng −13,7 % / −13,6 %; chặng 2 (PA2) đã làm và đo 2026-12-24, `doc/experiments/2026-12-24_p2_pa2.md`: cả mạng −22,9 % / −15,6 % so với mạch cũ, WNS +0,107 ns; **chờ chủ dự án quyết có đổi mặc định sang `PASS_OVERLAP = 2` không**; hồi quy đầy đủ; Vivado |
| P3 | Giữ weight trong PE với layer vừa dung lượng (báo cáo mục 7.3) | Như P2; kiểm dung lượng RAMB18 bằng tổng hợp |
| P4 | Activation 8 bit trên đường tới PE | Trước hết đọc bộ chuyển iact: 72 chu kỳ bị chặn bởi độ rộng bus hay bởi `NUM_GLB_IACT` |
| P0c | Đổi nhãn filter và mặt nạ lồng nhau cho bản dựng khác (báo cáo mục 6.4, 6.5) | Chỉ khi cần chạy trên bản dựng khác bản gốc |

---

## 9. Thứ tự, phụ thuộc và thời gian (ước lượng thô)

```
Bước 0 ─► P0.1 ─► P0.2 ─► P0.3 (fixed + --epochs 0) ─┬─► P0.3 (srste) ─► P0.4 ─► P0.5 ─► P0.6 ─► G0 ──────────┬─► P0.7 (xong 2026-12-21)
                                                     │                                                        │
                                                     │                                                        │ nm50_ft, nm25_sr (G0 duyệt 2026-12-21)
                                                     │                                                        ▼
                                                     └─► nm50_os, nm25_os ─► P1.1 ─► P1.2 ─► P1.3 ─► P1.4 ─► P1.5 ─► P1.6 ─► P1.7 ─► G1
```

| Phần | Công dev | Thời gian máy |
|---|---|---|
| Bước 0 | 0,5 ngày | ~30 phút (4 lần đo độ chính xác) |
| P0.1–P0.3 | 4 ngày | — |
| P0.4–P0.6 | 1 ngày | ~1,5 giờ huấn luyện + ~1 giờ đo (thực tế: ~1,2 giờ huấn luyện, ~30 phút đo 4 cái một lúc) |
| P0.7 (tuỳ chọn) | 0,25 ngày | ~30 phút huấn luyện + ~15 phút đo; không cùng lúc với P1.5 (thực tế: 19 phút + 4 phút, máy rảnh, 8 luồng) |
| P1.1–P1.4 | 3,5 ngày | — |
| P1.5 | 0,5 ngày theo dõi | ~1,2 giờ VGG16 (Verilator, 18 lần chạy) + 2 × 3–4 giờ hồi quy (Icarus) + ~5 phút 12 ca mốc |
| P1.6–P1.7 | 1 ngày | — |
| **Tổng** | **khoảng 10 ngày công** (P0 và P1 song song được, xem sơ đồ) | |

---

## 10. Bàn giao (checklist)

- [x] `tools/nm0_geometry.py`, `geometry_base.json` (P0.1, 2026-12-19)
- [x] `models/nm0_mask.py`; `models/train_cifar.py` có `--nm0*` (P0.2, P0.3)
- [x] `test/test_nm0_groups.py`, `test/test_nm0_mask.py`, test huấn luyện, `test/test_wght_block.py` (P0 xong: ba file đầu, test huấn luyện = `test/test_train_nm0.py`; `test_wght_block.py` của P1 xong 2026-12-21 ở P1.4, 38 test)
- [x] `conv_wght_encoding.encoded_words`, `ConvWghtStreamMapper.pe_columns`, `longest_wght_block`, cờ `OPENEYE_WGHT_BLOCK` (P1.1 xong 2026-12-21: `encoded_words`, `pe_columns`; P1.2 xong 2026-12-21: `longest_wght_block`; P1.3 xong 2026-12-21: cờ `OPENEYE_WGHT_BLOCK=longest`, `set_wght_block`; `doc/experiments/2026-12-21_nm0_p1.md`)
- [x] `doc/experiments/<ngày>_nm0_p0.md` + thư mục (script, log, `eval/*.json`): `doc/experiments/2026-12-19_nm0_p0.md`, tổng kết ở mục 0
- [x] `doc/experiments/<ngày>_nm0_p1.md` + thư mục (script, log, `profile.json`, kết quả hồi quy): `doc/experiments/2026-12-21_nm0_p1.md` (xong 2026-12-22, mục 9)
- [x] Dòng nhật ký trong `README_FI.md` cho P0 và P1 (P0 xong 2026-12-21, P1 xong 2026-12-22)
- [x] Bảng G0 điền đủ (2026-12-20); chủ dự án chốt D5 và duyệt G0 2026-12-21 (`nm50_ft`, `nm25_sr`)
- [x] Tài liệu P0: sửa câu kết luận về SR-STE (mục 5, "Kết quả P0 và G0") (2026-12-21)
- [x] P0.7 `nm25_ft12` (tuỳ chọn): `eval/nm25_ft12.json`, kết quả `paired.py`, một mục trong tài liệu P0 (2026-12-21, mục 7)
- [ ] Bảng G1 điền đủ; danh sách câu hỏi cho Q1

---

## Phụ lục A. Số liệu tham chiếu

| Số | Giá trị | Nguồn |
|---|---|---|
| VGG16-narrow gốc: float / ONNX Runtime / chip | 90,72 / 90,67 / 90,67 % | `doc/experiments/2026-12-11_act_round/eval_round.json` |
| Chu kỳ ảnh 0, chế độ (1,1) | 931.228 (compute 683.330, load_wght 149.580, convert_iact 54.406, writeback 30.692, pooling 11.264) | `analysis.json` → `profile_total`, `profile_phases` |
| Một lượt L3 (đo) | gửi weight 98 ‖ gửi iact 72, MAC 88, phần khác 19; tổng 205 | báo cáo mục 4.2 |
| Khối weight mỗi PE, VGG16-narrow | dense 96 word (12 cột × 8); 50 %: 48; 25 %: 24 | báo cáo mục 2.2 |
| Tỉ lệ \|w\| giữ lại sau chiếu (M0 = 16) | 50 %: 77,5 % (không cấu trúc 80,9 %); 25 %: 47,2 % (54,0 %) | `analysis.json` → `l1_kept` |
| Checkpoint không cấu trúc vi phạm quy tắc 50 % | w50_ft 50,3 % số cột, w70_ft 8,6 %, w80_ft 1,5 % | `analysis.json` → `violations` |
| Khối dài nhất / dense của checkpoint không cấu trúc (phương án C) | w50_ft 69 %, w70_ft 52 %, w90_ft 29 % | `analysis.json` → `unstructured_blocks` (xấp xỉ cách chia kênh cho PE) |
| Checkpoint đã duyệt ở G0: chip / float | `nm50_ft` 90,43 / 90,47 %; `nm25_sr` 89,76 / 89,73 % | `doc/experiments/2026-12-19_nm0_p0/eval/*.json` |
| Số 0 của activation theo MAC (`act_zero_fraction_mac`) | base 48,97 %; `nm50_ft` 48,58 %; `nm25_sr` 47,23 %; `nm50_os` 45,88 %; `nm25_os` 36,95 % | như trên |
| Unit test | 822 passed (19/12); 907 sau P0 (21/12) | Bước 0; mục 5, "Kết quả P0 và G0" |
| Hồi quy RTL | 287 / 287 PASS (08/12) | README_FI mục hồi quy |

## Phụ lục B. Quy tắc cột và cách mã hoá (để tự kiểm)

Mỗi ô CSC 12 bit = {số 0 đứng trước: 4 bit, giá trị: 8 bit}; một word 24 bit chứa 2 ô; mỗi cột bắt đầu ở đầu word. Số 0 ở
giữa cột được ghi vào ô của giá trị khác 0 đứng sau. Số 0 ở cuối cột không có ô nào sau để ghi, nên tốn thêm một ô kết
thúc, trừ khi ô đệm của word cuối che được đúng một số 0. Vì vậy:

```
words(cột) ≤ W   ⇔   nnz(cột) + [cột[M0−1] == 0] ≤ 2W          (M0 ≤ 16)
```

Điều này đã được kiểm bằng cách duyệt hết mọi cột với bộ mã hoá thật cho M0 = 16, 8, 4 (`analysis.json` → `rule`). Phép
chiếu giữ vị trí cuối vì bỏ nó cũng không tiết kiệm được ô nào (số 0 ở cuối vẫn tốn ô kết thúc), còn giữ nó thì được thêm
một giá trị thật.
