# Rà upstream 12340ab..0c5c303 (8 commit, 20–27/11/2026): đánh giá từng commit và có nên lấy về dev không (2026-11-29)

Đây chỉ là phân tích và đo trên các worktree tạm của upstream; **dev không đổi gì**. Lần rà trước dừng ở `12340ab` (`2026-11-21_upstream_12340ab_review.md`). Các nhánh khác của upstream không có commit mới kể từ lần rà đó (`DAG`, `gemm`, `dev_asic_sg13g2` 13/11 là luồng ASIC, `no_sparsity`, …).

## 0. Kết luận

- **Không lấy commit nào về dev**, kể cả lấy riêng từng commit:
  - Ba commit RTL nhỏ (`a26a1d0`, `2034595`, `8e2dbcd`) sửa mã mà dev đã viết khác, hoặc phụ thuộc công thức Python của riêng upstream.
  - Commit tính năng (`3096593`, nối nhánh kiểu SqueezeNet) **sai ngay ở cấu hình mặc định của chính upstream** (mục 2), lại kéo theo việc bỏ định dạng iact sparse.
  - Hai commit Python lớn và commit testbench viết lại gần như toàn bộ phần mà dev đã sửa hơn 50 lỗi.
- **Hướng của upstream** (rõ thêm qua 3 lần rà gần đây):
  - Datapath dense trước hết: PE 1 phép nhân, iact 2 channel mỗi word, bỏ overhead sparse khỏi bộ đệm iact.
  - Mở rộng loại mạng: FC, nhánh / nối, residual, VGG-16 224×224 với bộ đệm 2^23–2^24.
  - Mặc định DMA 32 bit, psum 32 bit.
  - Hạ tầng mô phỏng: Verilator, tính trước, chạy song song.
  - Dev đi hướng khác: sparse, độ trễ / băng thông, kiểm từng chu kỳ. Upstream hiện chỉ còn được giữ đúng ở **1 cluster** (CR 1 × CC 1).
- **Ý tưởng nên học (tự làm trên dev, không merge):**
  1. **Chạy mô phỏng dev bằng Verilator** thay cho Icarus (mục 3). Đã thử một layer của dev: PASS, khớp từng chu kỳ với Icarus, mô phỏng vài giây nhưng biên dịch khoảng 9 phút. Đáng làm cho các phép quét dùng chung một bản biên dịch và cho các mạng chạy lâu.
  2. Tách tính trước Python khỏi mô phỏng RTL, để chạy song song nhiều ca.
  3. Khi cần mạng lớn hơn: nới bộ đếm vòng psum (dev đang 8 bit) và độ rộng địa chỉ iact theo nhánh.

## 1. Từng commit

| Commit | Ngày | Nội dung (thuật toán / hướng) | So với dev | Lấy? |
|---|---|---|---|---|
| `07b8445` Added state check for tb | 20/11 | Testbench: theo dõi và in tên trạng thái FSM chính mỗi lần đổi (`monitor_fsm`); sửa đường mô hình cho layer `concat` (dùng `fmap[...][0]`). Chỉ công cụ gỡ lỗi. | Dev có profiler theo trạng thái FSM (`OPENEYE_PROFILE`), `OPENEYE_PROBE_FSM`, `OPENEYE_FAIL_ON_STALL`: đã đủ hoặc hơn. | Không |
| `3096593` Re-Enabled Concatenating Layers (SqueezeNet) | 23/11 | **RTL:** `CONCANTENATE_EN` (khi BRANCHES > 1). Trong `CONVERT_IACT`, sau `concat_limit` bước thì chuyển `choose_iact_buffer` sang bộ đệm của nhánh kia: nối channel của hai nhánh khi đọc. Địa chỉ iact rộng `BUFFER_WIDTH_IACT − log2(BRANCHES)`. **Bỏ overhead sparse khỏi bộ đệm iact** (`iact_stream_constructor.v`: `WORDS_PER_TRANS` theo 8 bit, ghi chỉ phần giá trị; `data_pipeline_iact.v` dịch 8 thay vì 12). PE mặc định `NUM_GLB_IACT` 1, `TRANS_BITWIDTH_IACT` 16. **Mặc định mới:** DMA 32, `IACT_RAM_CELLS` 4, psum 32, bộ đệm 2^23 / 2^24, `QUANT_AMOUNT` 1024, `TRANS_WORDS` 4. **Python:** chọn khe iact vào / ra theo đồ thị layer (`prev_layers` / `next_layers`); model `Concat_Block`, VGG-16 224×224; đổi cách tính `psum_add_up`. Còn dấu vết gỡ lỗi: `concat_limit` tính rồi ghi đè `= 4 − 1`; hai vòng `for` lồng nhau dùng chung biến `a`. | Dev không có concat. Đổi định dạng iact **phá đường sparse** của dev (dev lưu {overhead, giá trị} trong bộ đệm iact). Mặc định mới khác mọi mốc của dev. **Đo: `Concat_Block` sai ở cấu hình mặc định của upstream (16/16 map); FC cũng sai** (mục 2). | Không. Theo dõi tính năng nối nhánh: nếu dev cần SqueezeNet / nhánh thì tự làm trên định dạng iact của dev. |
| `a26a1d0` Corrected one missaligment | 24/11 | `iact_stream_constructor.v`: vòng ghi GLB iact dừng ở `needed_iact_buffer_words − 1` thay vì `== needed_iact_buffer_words`. | Dev giữ `==` (dòng 638) và Python dev tính `needed_iact_buffer_words` cho đúng điều kiện đó (ghi đúng N word, mọi test PASS). Lấy riêng dòng này thì dev mất một word. | Không |
| `8137f7b` Performance (Python) | 24/11 | Viết lại các mapper (`conv` / `dense` / `dw` / `iact` / `layer` / `pooling` / `psum` / `wght_stream_mapper`) cho nhanh hơn: −3.768 / +2.593 dòng, tách hàm, bỏ cấu trúc trung gian. Regmap: `psum_pagu_loop_limit_*` 12 bit → `LIMIT_SIZE_PSUM`. | Dev sửa chính các file này qua #17, #19, #22, #26, #39, #40, #45, #47, #50, #7 và guard nhóm A. Merge là viết lại lần nữa. Lợi chỉ là thời gian Python: đo trên dev, Python tốn **≤ 19,5 s / 83,5 s** của một layer 14×14×16 → 32 (≤ 23 %), phần còn lại là Icarus. | Không |
| `2034595` Parameter is also now the same for regs | 24/11 | `psum_pipeline.v`: bộ đếm `psum_cycle_loop_cnt_1..4` 12 bit → `LOOP_LIMIT_SIZE` (khớp regmap mới). | Dev có bộ PAGU psum cũ, bộ đếm 8 bit, khớp trường regmap 8 bit của dev. Không cùng mã. Ghi nhớ: mạng lớn hơn cần nới cả trường lẫn bộ đếm. | Không (ghi nhớ) |
| `aee6e2c` DRAM numpy | 24/11 | `DRAM.py` sang mảng numpy, **đổi bộ sinh ngẫu nhiên** (`np.random.default_rng` thay `np.random.seed`); viết lại `layer_parameters.py` (−2.278 dòng), `rtl_test_utils.py`, `test_utils_main.py`, testbench. | Cùng seed nhưng ra dữ liệu khác, nên sẽ mất so sánh với mọi mốc của dev (chu kỳ sparse phụ thuộc dữ liệu). Các móc `OPENEYE_SEED`, `OPENEYE_IACT_ZERO_FRACTION`, `OPENEYE_WGHT_ZERO_*` nằm trong `DRAM.py` của dev. | Không |
| `8e2dbcd` Fixed a counting error | 25/11 | `psum_pipeline.v`: điều kiện `results_ready` duyệt `NUM_GLB_PSUM` GLB (trước `(NUM_GLB_PSUM+1)/2`), chỉ số ready / router mode theo từng GLB. | Dev đã viết lại khối này (#14 `results_ready_calc`, #28 kiểm GLB lẻ bằng `chain_ready_terms`). Mã của upstream không còn trong dev. | Không |
| `0c5c303` First steps for parallel layer simulation | 27/11 | Hạ tầng mô phỏng: testbench tách **tính trước** (`ModelExecutionPlan`, `precompute_model_artifacts`, `run_precompute_only`: tham chiếu và luồng DMA của mọi layer) khỏi chạy RTL. Makefile mặc định **Verilator** (`-O3 --x-assign fast --x-initial fast`), đích `compile_only` / `gen_files`, thư mục chạy riêng cho mỗi lần thử (`sim_dir`), `--target-dir` cho file sóng. "Song song" là chạy nhiều ca / layer cùng lúc trên máy, không phải phần cứng chạy song song các layer. | Dev chạy Icarus tuần tự, nhiều tiến trình (`run_*.py`, 6–8 job). Ý tưởng Verilator đáng làm (mục 3). Chạy từng layer riêng từ tham chiếu không thay được phép đo cả mạng của dev (ghi ngược trên chip giữa các layer). | Không merge; học ý tưởng Verilator |

Độ lệch giữa hai nhánh:
- Nền chung là `c4bd562` (02/10); từ đó upstream có 58 commit, dev có 105.
- `git diff dev upstream/main`: `hdl/` +1.090 / −1.377 dòng, `src/open_eye/` +6.116 / −11.123, `test/` +1.560 / −4.982.

## 2. Chạy thử upstream `0c5c303`

### 2.1 Theo luồng Makefile của chính upstream

Cấu hình mặc định của họ: Verilator 5.044, dense, `PARALLEL_MACS` 1, DMA 32, psum 32, CR 1 × CC 1, BRANCHES 2. Độ sâu bộ đệm hạ xuống 2^12–2^14 cho vừa 7 GB bộ nhớ. Script `2026-11-29_upstream_0c5c303_review/mkv.sh` và `mk_all.sh`.

| Ca | Kết quả | Thời gian mô phỏng | Ghi chú |
|---|---|---:|---|
| `Conv_Pool_Conv` 16×2×4 → 16 (mặc định Makefile) | **PASS** | 122.130 ns | 0,99 s chạy thật, cả lệnh 1:39 phút (gồm biên dịch) |
| `Concat_Block` (mới ở `3096593`) | **FAIL**: 16 / 16 map của layer cuối (sau nối) sai | 670.760 ns | Các layer trước nối khớp tham chiếu (kiểm bộ đệm iact OK) |
| `Convolution_Single` 8×8×4 → 16 | **PASS** | 84.570 ns | |
| `FC` (Conv → Flatten → Dense 512 → 10) | **FAIL**: layer Dense đọc `fully_connected_layer = 0`, số word output 9 / 10 | 117.930 ns | Lần rà 21/11 (`12340ab`): FC PASS ở luồng của họ, nên đây là hồi quy |
| `Convolution_Single` 8×8×4 → 16, sparse, PM 2 | **PASS** | 68.570 ns | Dữ liệu không có số 0 (mặc định Makefile) |
| `Convolution_Single` 8×8×4 → 16, CR 2 × CC 2, PM 2 | **FAIL**: 16 / 16 map | 52.500 ns | |
| CR 2 × CC 2, PM 1 | **FAIL**: 16 / 16 map | 56.570 ns | Sai do nhiều cluster, không do PM 2 |
| Sparse PM 2, có số 0 ở iact / weight (`USE_SPARSE_IACTS` / `USE_SPARSE_WEIGHTS` = 1) | **PASS** | 56.710 ns | Nhanh hơn ca không có số 0 (68.570 ns): bỏ qua số 0 chạy được ở 1 cluster |

### 2.2 Bộ 18 ca của lần rà 21/11, cấu hình dev dùng

Cấu hình: Icarus, CR 2 × CC 2, PM 2, DMA 64, psum 20, seed 1, các mặc định của `12340ab` đặt lại bằng biến môi trường. Script `2026-11-29_upstream_0c5c303_review/run1.sh` và `jobs.txt`; kết quả trong `matrix_old_defaults.txt`.

| Ca | `12340ab` dense | `0c5c303` dense | `12340ab` sparse | `0c5c303` sparse |
|---|---|---|---|---|
| c1 8×4×4 → 16 | PASS | FAIL | FAIL | FAIL |
| c2 8×4×2 → 16 | PASS | FAIL | FAIL | FAIL |
| c3 8×4×3 → 16 | FAIL | FAIL | FAIL | FAIL |
| c4 8×4×8 → 16 | PASS | FAIL | FAIL | FAIL |
| c5 8×4×16 → 16 | PASS | FAIL | FAIL | FAIL |
| c6 8×8×4 → 16, GLB iact 3 | PASS | FAIL | FAIL | FAIL |
| c7 8×8×2 → 16, GLB iact 3 | PASS | FAIL | FAIL | FAIL |
| c8 28×28×1 → 32 | PASS | PASS | FAIL | **PASS** |
| c9 / c10 / c11 / c13 (chuỗi, Conv-Pool-Conv, 6 channel) | FAIL | FAIL | FAIL | FAIL |
| c12 chuỗi 8 channel | PASS | FAIL | FAIL | FAIL |
| d1 GEMM 64 → 10, d3 GEMM 1568 → 32 | PASS | FAIL | FAIL | FAIL |
| d4 GEMM 3136 → 10, d6 MLP | FAIL | FAIL | FAIL | FAIL |
| d10 MNIST | PASS | FAIL | FAIL | FAIL |
| **Tổng (18 ca)** | **11** | **1** | **0** | **1** |

- **Ở cấu hình dev dùng, upstream mới chỉ còn đúng ca 1 channel** (c8, cả hai chế độ). Các ca khác sai: map lệch hàng hoặc bằng 0, lỗi bộ đệm iact ở các chuỗi, GEMM / MNIST sai.
  - Kết quả này khớp với luồng Makefile ở mục 2.1: CR 2 × CC 2 sai ngay cả ở các mặc định mới của upstream.
  - Nguyên nhân chính là `3096593`: bỏ overhead khỏi bộ đệm iact, đổi cách tính `psum_add_up`, đổi mặc định. Upstream giờ chỉ được giữ đúng ở 1 cluster.
- Cùng 18 ca trên dev (`6a7a323`, 21/11): **16 / 18 đúng ở mỗi chế độ**. Hai ca sai là 3 và 6 channel; ca 3 channel đã sửa ở #7 ngày 22/11, ca 6 channel là #45.
- `c8`: số ns gấp đôi lần rà trước (752.420 so với 376.210) chỉ vì testbench mới chạy clock 20 ns thay vì 10 ns, nên số chu kỳ không đổi.
- Ca `c14_concat` qua bộ chạy này dừng vì tôi đặt sai số layer chờ đợi (4, model có 6). Đây là lỗi của ca, không phải của upstream; `Concat_Block` đã được kiểm ở mục 2.1.

## 3. Ý tưởng nên học: mô phỏng bằng Verilator

- **Số đo trên upstream:** Verilator chạy một conv trong 0,7–1,0 s, thêm khoảng 1,5 phút biên dịch.
- **Số đo trên dev:** cùng loại layer chạy Icarus mất khoảng 64 s. Nặng nhất là các phép quét: bước 1 của P1 mất 5,5 giờ, bước 2 mất 3 giờ, quét channel 28 lần chạy.
- **Thử trên dev:** layer 14×14×16 → 32 sparse, chạy bằng Verilator 5.044 qua cùng `test_conv_const` (`2026-11-29_upstream_0c5c303_review/test_verilator_dev.py`, `-Wno-fatal -O3`, RTL dev không sửa).
  - **PASS, và khớp từng chu kỳ với Icarus:** 32.725 chu kỳ, mọi pha giống hệt `doc/perf/channels_zero_skip_2026-11-27/c16_a0_sparse.json` (`dev_verilator_profile.json`).
  - Thời gian: mô phỏng cộng Python 16,6 s, nhưng **biên dịch khoảng 9 phút** (máy đang chạy song song 3 job Icarus). Icarus mất 83,5 s cho cả ca.
  - Vì vậy Verilator chỉ lợi khi một bản biên dịch dùng cho nhiều lần chạy (các phép quét chỉ đổi dữ liệu hoặc biến môi trường, không đổi tham số), hoặc khi chạy lâu (MNIST, mạng lớn). Bộ chạy hiện nay biên dịch lại mỗi ca (`force_compile=True`, mỗi ca một thư mục).
- **Việc cần làm, nếu bạn đồng ý** (chỉ hạ tầng kiểm, không sửa RTL):
  - thêm lựa chọn `OPENEYE_SIM=verilator` cho các runner của `test/cocotb_fpga`;
  - dùng chung bản biên dịch theo bộ tham số dựng cho các ca của một phép quét;
  - so từng chu kỳ với Icarus trên 12 ca mốc;
  - xử lý cảnh báo của Verilator: lint baseline đang dùng 5.020;
  - giữ Icarus làm mặc định cho đến khi khớp.

## 4. Tệp

| Tệp | Nội dung |
|---|---|
| `2026-11-29_upstream_0c5c303_review/mkv.sh`, `mk_all.sh`, `makefile_flow.txt`, `makefile_flow_details.txt` | Luồng Makefile của upstream, kết quả, dòng lỗi của từng ca |
| `2026-11-29_upstream_0c5c303_review/run1.sh`, `cases.txt`, `jobs.txt`, `matrix_old_defaults.txt` | Bộ 18 ca × sparse / dense (+ `Concat_Block`) theo cấu hình dev |
| `2026-11-29_upstream_0c5c303_review/test_verilator_dev.py`, `dev_verilator.txt`, `dev_verilator_profile.json` | Một layer của dev bằng Verilator: thời gian, profile (so với `doc/perf/channels_zero_skip_2026-11-27/c16_a0_sparse.json`) |

Worktree tạm (đã xoá sau khi rà): `git worktree add --detach <dir>/up_new upstream/main` (Icarus) và `<dir>/up_mk` (Makefile).

```bash
xargs -P 3 -L 1 doc/experiments/2026-11-29_upstream_0c5c303_review/run1.sh < jobs.txt
doc/experiments/2026-11-29_upstream_0c5c303_review/mk_all.sh <dir>/up_mk
```
