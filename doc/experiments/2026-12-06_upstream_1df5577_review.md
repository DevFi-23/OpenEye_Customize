# Rà upstream `0c5c303..1df5577` (2026-12-06)

Lần rà trước dừng ở `0c5c303` (`2026-11-29_upstream_0c5c303_review.md`). Từ đó `upstream/main` có 16 commit (12 commit
thường, 4 merge), tới `1df5577` (04/12). Các nhánh khác của upstream không có commit mới (`dev_asic_sg13g2` vẫn ở
`d4b8afc` của 13/11, đã rà 21/11). Chỉ phân tích và chạy thử trên một worktree tạm của upstream; **dev không đổi gì**.

Tiêu chí như các lần trước: đánh giá theo thuật toán và hướng đi, không theo việc mã có ghép được hay không (dev đã khác
upstream nhiều, mọi ý tưởng đáng lấy sẽ được viết lại trên dev).

## 0. Kết luận

**Không lấy commit nào về dev.** 16 commit gồm: hạ tầng (ghim Python 3.13 / uv, `.gitignore`, GitHub Actions đẩy sang
Codeberg / GitLab bằng secret), bộ chạy hồi quy của họ, chế độ mô phỏng từng layer riêng, và ba thay đổi ánh xạ
(`5a09d85` FC, `68f1e77` đặt nhóm filter theo biên cluster, `c5af7b1` ảnh rộng hơn dãy cluster). Ba thay đổi ánh xạ là
upstream **bắt kịp** những gì dev đã có và đã kiểm đúng từng bit (nhiều cluster, ảnh 28 rộng, FC, lặp X), không có thuật
toán mới cho dev.

Chạy thử bằng luồng Makefile của chính họ (Verilator, 19 ca, mục 2):

- **Tiến bộ thật của upstream:** dense nhiều cluster (2 × 2) nay đúng, cả khi chạy cả mạng (`Conv_Pool_Conv` 6 layer,
  `Convolution_Stack`), ảnh rộng 28 / 32, FC. Lần rà 29/11 các ca 2 × 2 đều sai.
- **Còn sai:** `Concat_Block` (layer sau concat; các lần chuyển giữa layer đúng) và sparse khi weight có số 0 trên nhiều
  cluster (1 cluster và iact-only đều đúng). Dev đúng ở cả hai đường này.
- **Hướng đi:** upstream chạy model lớn (VGG-16 224, α = 0,25) bằng bộ đệm weight 2^24 hàng **chỉ có trong mô phỏng**;
  họ chưa có lời giải phần cứng cho B1 (#29) của dev. Không có gì để lấy cho VGG16.

**Hai ý tưởng nên làm lại trên dev** (mục 3, chỉ testbench / Python, cần bạn đồng ý): chế độ mô phỏng một layer riêng
(từ `5a09d85`) và bộ chạy hồi quy theo tầng (từ `a26b45a`).

**Một điểm đáng ghi từ commit cũ hơn của upstream** (`b10db82`, 04/11, không lấy hồi đó vì đi kèm phần viết lại DW):
upstream đã tham số hoá bộ đếm lô channel (`CHANNEL_CYCLE_WIDTH`, 12 bit trong `OpenEye_FPGA.v`, trường
`iact_channel_max_cycles` cùng độ rộng), tức đã tránh B3 của dev (`2026-12-06_vgg16_blockers.md`). Bộ đếm trong
`psum_pipeline.v` của họ vẫn 8 bit (B4 vẫn còn ở upstream). Khi làm V1, dùng cùng tên tham số `CHANNEL_CYCLE_WIDTH` để dễ
so với upstream sau này.

## 1. Từng commit

| Commit | Ngày | Nội dung (thuật toán / hướng) | So với dev | Lấy? |
|---|---|---|---|---|
| `a29e0bd` Pin Python and dependency versions, uv (PR #3, merge `efd62c6`) | 31/10, merge 04/12 | Ghim Python **3.13** (`requires-python >= 3.13, < 3.14`), TensorFlow ≥ 2.21, cocotb ≥ 2.1, pytest ≥ 9.2, Sphinx; thêm `uv.lock` (1.000 dòng) | venv của dev: Python 3.10, cocotb 2.0.1, TF 2.21. Lấy về thì `pip install -e .` từ chối Python 3.10 | Không. Ghi nhớ: khi nâng môi trường thì làm khoá phiên bản riêng của fork |
| `74051b0` README "Getting started" (PR #3) | 31/10 | Hướng dẫn `uv sync` | Đi cùng commit trên | Không |
| `d98e073`, `60a9d13` .gitignore | 29/11 | Bỏ qua `AGENTS.md`, `plans/*` (hai commit giống nhau, một qua merge `5c17e62`) | Không liên quan | Không |
| `a26b45a`, `13c5bb1` `test/run_regression.py` | 29/11 | Bộ chạy hồi quy theo tầng (0 Python, 1 RTL đơn vị, 2 cocotb_fpga, 3 transformer / parallel), mỗi mục một tiến trình pytest, log và tóm tắt, `--jobs` (hai commit cùng nội dung) | Dev chạy hồi quy bằng danh sách test trong các script lô (`verify.sh`, 266 test, `xargs -P 6`). Bản upstream gắn với máy của họ (`openeye_env`, thư viện `/usr/lib64`) và test của họ | Không lấy mã. **Ý tưởng nên làm**: một `tools/run_regression.py` của fork thay các danh sách rải rác (chỉ Python, không RTL) |
| `5c17e62` Merge old gitnrw main | 29/11 | Chỉ merge hai commit trên | | Không |
| `5a09d85` Changed simulations to parallel simulations | 30/11 | **Mô phỏng từng layer riêng, song song** (`ISOLATED_LAYER_TRIALS`, `TARGET_LAYER_IDX`, `make run_isolated`): tính trước kế hoạch cả model (`execution_plan.py`, `plan.pkl`), mỗi layer một tiến trình mô phỏng, reset DUT rồi nạp input tham chiếu của layer đó qua DMA. Tách `rtl_test_utils.py` thành `rtl_buffer_utils` / `rtl_debug_monitors` / `rtl_stimulus` / `rtl_stream_checkers`. Kèm: RTL đường FC trong khối `iact_to_psum` mới của họ, bỏ một lệnh tăng `psum_cycle_loop_cnt_2` ở `PSUM_SEND_RESULTS`, công thức `fsm_psum_limit` (+12), `iact_glb_writing_cycles`, `psum_output_words` | Dev không có khối `iact_to_psum_x_pos_counter` (từ các commit concat chưa lấy), nên phần RTL FC không áp dụng. Lệnh tăng thừa cũng có ở dev (`psum_pipeline.v:866`) nhưng vô hại: bộ đếm không được đọc ở trạng thái đó và được xoá trước `SEND_PSUM_TO_IACT` (dòng 843). Testbench của dev đã khác hẳn (profiler, định dạng theo layer, phép kiểm tra) | Không merge. **Ý tưởng nên làm** (mục 3): chế độ chạy một layer riêng trong testbench của dev, để gỡ lỗi và đo mạng sâu (VGG16) nhanh hơn. Không thay được phép chạy cả mạng (bỏ qua đoạn chuyển psum → iact trên chip giữa các layer, nơi nhiều lỗi của dev nằm: #25, #49) |
| `7289453` Removed .pkl from git | 01/12 | Xoá `plan.pkl` lỡ commit | | Không |
| `68f1e77` Added changes to mapper for reuse of values | 01/12 | **Ánh xạ X theo nguyên cluster**: `needed_clusters = ⌈W_out / PEs_X⌉`, làm tròn theo số cột cluster (`reserved_clusters`), các cluster còn lại tính filter khác (`different_kernels_per_calculation`); `x_values_per_cycle`, PAGU psum, `start_param_array` (mọi cluster) theo đó. RTL: bỏ mặt nạ bật GLB weight theo hàng cluster (`wght_enable_i_reg <= ~0`). Bật lại model **VGG-16** trong `data_create` (ảnh 224 × 224, α = 0,25, vài conv còn bị chú thích) | Dev có ánh xạ X riêng (`iact_x_line_repetitions`, kẹp #50, #7, stride #41) chạy đúng từng bit với ảnh 28 rộng (MNIST, CR 2 × CC 2). Mặt nạ GLB weight của dev cần cho các layer dùng một phần cluster. Dev đã có cùng ý tưởng (nhiều filter một lúc trên các cluster thừa: `different_kernels_per_calculation`, chia PE theo bề rộng psum làm tròn `NUM_GLB_PSUM`, cùng mã PAGU psum và luồng weight). Số nhóm filter upstream tính bằng đúng công thức của dev (`check_for_multiple_lines_per_computation` không đổi); commit chỉ đổi **chỗ đặt** nhóm: mỗi nhóm bắt đầu ở biên cluster (`psum_pagu_cs_inc[0] = reserved_clusters`, `reserved_clusters = needed + needed mod CC`) và mọi GLB weight luôn bật | **Không.** Không có thuật toán mới so với dev, chỉ là cách sắp khác cho cùng số nhóm. Phần bật lại VGG-16 224 trong `data_create` dựa vào bộ đệm weight 2^24 mô phỏng (mục dưới) |
| `c5af7b1` Fixed Scaling Issues | 02/12 | Ảnh rộng hơn cả dãy cluster: chia X thành nhiều vòng (`needed_cycles = ⌈needed_cluster_rows / clusters_y⌉`), `iact_x_add_up` theo đó. `test_single_layers.py` chạy các layer song song bằng luồng (`ThreadPoolExecutor`), mặc định Icarus, xung 10 ns | Dev đã có (lặp X `iact_x_line_repetitions`, kẹp #50 cho `iact_x_add_up` 12 bit, stride #41; MNIST 28 rộng ở CR 2 × CC 2). Cả hai đệm chiều X tới bội của số PE dùng trong một vòng (dev: `calculation_ress`, `layer_parameters.py:905`) | **Không.** Chạy layer song song bằng luồng: cùng ý tưởng mục 3.1 |
| `4a5c374`, `ac67d62` GitHub Actions (PR #6, #7) | 03/12 | Đẩy `main` sang Codeberg bằng `secrets.CODEBERGTOKEN`; kích GitLab CI | Hạ tầng của upstream. Trên fork công khai của mình, workflow sẽ chạy và thất bại (không có secret), hoặc cố đẩy sang mirror của họ | **Không bao giờ** |
| `65373aa`, `1df5577` | 04/12 | Merge PR #6, #7 | | Không |

Một điểm hướng đi đáng ghi: upstream chạy model lớn bằng **bộ đệm mô phỏng rất lớn** (`Makefile`: `BUFFER_WIDTH_WGHT=24`,
tức 2^24 hàng weight; mặc định Python 2^23 / 2^24 từ `3096593`), không tổng hợp được trên FPGA. Họ chưa có lời giải
phần cứng cho việc weight của layer lớn không vừa bộ đệm (#29 của dev, `2026-12-06_vgg16_blockers.md` B1).

## 2. Chạy thử upstream `1df5577`

Luồng Makefile của chính upstream (`make run`), Verilator 5.044 (`SIM=verilator`; Makefile mới mặc định Icarus, chậm
hơn khoảng 10 lần: ca đầu chưa xong sau 25 phút), độ sâu bộ đệm như lần rà 29/11 (2^12 / 2^13 / 2^14), seed 1.

**Mặc định của Makefile đã đổi** so với `0c5c303`: `CLUSTER_ROWS = CLUSTER_COLUMNS = 2` (trước 1 × 1) và
`ISOLATED_LAYER_TRIALS = 1` (mỗi layer reset và nạp input tham chiếu riêng). Vì vậy mọi ca dưới đây chạy ở 2 × 2, và ca
nhiều layer chỉ kiểm từng layer riêng; mục 2.2 chạy lại cả mạng.

### 2.1 `mk_new.sh` (các ca của lần rà 29/11 + ảnh rộng)

| Ca | `0c5c303` (29/11) | `1df5577` | Thời gian mô phỏng |
|---|---|---|---:|
| `Conv_Pool_Conv` 16×2×4 → 16 (mặc định) | PASS (1 × 1, cả mạng) | PASS (2 × 2, từng layer riêng) | 873.060 ns |
| `Concat_Block` | FAIL 16/16 map | **FAIL 16/16 map** | 1.931.880 ns |
| `Convolution_Single` 8×8×4 → 16 | PASS (1 × 1) | PASS (2 × 2) | 54.970 ns |
| `FC` (Conv → Dense 512 → 10) | **FAIL** (`fully_connected_layer = 0`) | PASS (từng layer riêng) | 18.880 ns |
| Sparse, PM 2, dữ liệu không có số 0 | PASS (1 × 1) | PASS (2 × 2) | 52.330 ns |
| 2 × 2, PM 2 | **FAIL 16/16** | PASS | 50.900 ns |
| 2 × 2, PM 1 | **FAIL 16/16** | PASS (= ca 8×8 trên, cùng cấu hình) | 54.970 ns |
| Sparse, PM 2, **có số 0** ở iact và weight | PASS (1 × 1) | **FAIL 16/16 map** (2 × 2) | 47.910 ns |
| 28×4×2 → 16 (mặc định `test_single_layers`) | (chưa có) | PASS | 73.950 ns |
| 28×4×2 → 16, 2 × 2 | (chưa có) | PASS (cùng cấu hình) | 73.950 ns |
| 32×8×4 → 16, 2 × 2 (giống VGG) | (chưa có) | PASS | 156.570 ns |

Upstream đã tiến bộ rõ: Conv nhiều cluster (2 × 2) đúng, ảnh rộng 28 / 32 đúng, FC đúng ở từng layer. Còn sai: nối nhánh
(`Concat_Block`) và sparse khi dữ liệu thật sự có số 0 (đúng đường dev tối ưu).

### 2.2 Cả mạng (`mk_e2e.sh`, `ISOLATED_LAYER_TRIALS=0`)

Cùng các ca nhiều layer, chạy như một chương trình (psum của layer trước ghi lại bộ đệm iact trên chip, testbench kiểm
bộ đệm iact sau mỗi layer), như lần rà 29/11 và như mọi test của dev. Log xác nhận không còn dòng "Isolated Trial".

| Ca | `1df5577`, cả mạng | Thời gian mô phỏng | Chỗ sai |
|---|---|---:|---|
| `Conv_Pool_Conv` mặc định (6 layer, có Dense) | **PASS** | 872.860 ns | |
| `FC` (1 layer Dense) | PASS | 18.880 ns | |
| `Convolution_Stack` 8×8×4 → 16 | **PASS** | 166.020 ns | |
| `Concat_Block` | **FAIL 16/16 map** | 1.931.760 ns | Các lần chuyển giữa layer đúng (conv chung → 2 nhánh → concat); output của layer sau concat sai (f 0, x 0, y 0: tham chiếu 1.256, DUT 1.619) |
| `Conv_Pool_Conv` sparse PM 2, có số 0 | **FAIL** | 626.270 ns | Layer 0–3 đúng; bộ đệm iact sau layer 4 (conv → Dense) sai ngay word 0 |

Vậy ở 2 × 2, upstream nay chạy đúng cả mạng dense nhiều layer (`0c5c303`: chỉ đúng ở 1 cluster). Hai chỗ còn sai không
phải do chế độ chạy riêng từng layer.

### 2.3 Sparse có số 0 (`mk_sparse.sh`)

Ca 8×8×4 → 16, sparse, dữ liệu có số 0, để tách lỗi mới (regression) khỏi lỗi sparse nhiều cluster:

| Ca | Kết quả | Thời gian mô phỏng |
|---|---|---:|
| 1 × 1, PM 2, số 0 ở iact và weight (mặc định cũ) | **PASS** | 56.710 ns |
| 1 × 1, PM 1, số 0 ở iact và weight | **PASS** | 61.670 ns |
| 2 × 2, PM 2, chỉ iact có số 0 (`USE_SPARSE_WEIGHTS=0`) | **PASS** | 50.640 ns |
| 2 × 2, PM 2, số 0 ở iact và weight (mục 2.1) | FAIL 16/16 map | 47.910 ns |

Không phải lỗi mới: sparse vẫn đúng ở 1 cluster như ngày 29/11. Lỗi chỉ xuất hiện khi **weight có số 0 và nhiều
cluster**, tức đường weight CSC chạy trên 2 × 2 mà trước nay upstream chưa từng thử (mặc định cũ là 1 × 1). Dev không gặp
lỗi này: lưới số 0 ngày 04/12 (nền MNIST CR 2 × CC 2, 4 layer của mạng Bảng 2, weight 0 / 40 / 80 % bằng 0, chế độ (1,1)
weight CSC) 120 / 120 đúng từng bit (`doc/perf/zero_grid_2026-12-04`).

## 3. Ý tưởng nên làm trên dev (chỉ đề xuất)

1. **Chế độ chạy một layer riêng** (từ `5a09d85`): testbench của dev nhận `OPENEYE_LAYER_ONLY=<n>`, tính tham chiếu cả
   model bằng Python, rồi chỉ mô phỏng layer n với input tham chiếu nạp qua DMA như layer đầu. Nhiều layer chạy song song
   (mỗi layer một id thư mục riêng, tránh lỗi dùng chung thư mục tạm). Dùng để gỡ lỗi và đo từng layer của mạng sâu;
   kết quả cả mạng vẫn lấy từ lần chạy đầy đủ. Chỉ testbench / Python.
2. **Bộ chạy hồi quy của fork** (từ `a26b45a`): `tools/run_regression.py` gom danh sách test của dev theo tầng (unit,
   PE, hệ thống, Bảng 3), chạy song song, ghi tóm tắt; thay các danh sách viết tay trong script lô.

## 4. Tệp

| Tệp | Nội dung |
|---|---|
| `2026-12-06_upstream_1df5577_review/mk_new.sh`, `makefile_flow.txt` | Chạy thử upstream theo luồng Makefile của họ (dùng lại `2026-11-29_upstream_0c5c303_review/mkv.sh`, `mk_all.sh`), mục 2.1 |
| `2026-12-06_upstream_1df5577_review/mk_e2e.sh`, `makefile_flow_e2e.txt` | Các ca nhiều layer chạy cả mạng (`ISOLATED_LAYER_TRIALS=0`), mục 2.2 |
| `2026-12-06_upstream_1df5577_review/mk_sparse.sh`, `makefile_flow_sparse.txt` | Sparse có số 0: 1 cluster / 2 × 2 / chỉ iact, mục 2.3 |

Chạy lại: tạo worktree tạm của upstream (`git worktree add --detach <thư mục> 1df5577`), rồi từ gốc repo
`SIM=verilator doc/experiments/2026-12-06_upstream_1df5577_review/mk_new.sh <thư mục>` (tương tự `mk_e2e.sh`,
`mk_sparse.sh`; mỗi ca khoảng 2–4 phút; không chạy hai lô cùng lúc trên một worktree vì dùng chung `sim_build`).
