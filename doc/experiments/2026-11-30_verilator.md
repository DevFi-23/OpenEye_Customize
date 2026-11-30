# Verilator hay Icarus cho testbench của dev (2026-11-30)

**Đã triển khai (bạn đồng ý 2026-11-30)** theo đề xuất ở cuối tài liệu: `test/cocotb_fpga/sim_backend.py`, mục 4. Phần đo ban đầu (mục 1–3) giữ nguyên bên dưới.

Phần đo ban đầu, trước khi triển khai: Một layer của dev: Conv 14×14×16 → 32, CR 2 X 4 Y 3, sparse, seed 1, profiler bật, 32.725 chu kỳ. Chạy qua `test_conv_const` nguyên trạng; với Verilator thì thay bộ mô phỏng bằng `2026-11-30_verilator/test_verilator_dev.py`. Máy rảnh (WSL, 12 luồng, 7 GB).

| | Tổng thời gian | Biên dịch | Python sinh dữ liệu | Mô phỏng | Kết quả |
|---|---:|---:|---:|---:|---|
| Icarus (hiện nay) | 83,5 s | vài s | ≤ 19,5 s | khoảng 64 s (≈ 510 chu kỳ / s) | PASS |
| Verilator 5.044, `-CFLAGS -O1` | 190 s | khoảng 170 s | khoảng 15 s | 1–2 s | PASS, **32.725 chu kỳ, mọi pha giống hệt Icarus** |
| Verilator 5.044, `-O3 -CFLAGS -O3` (cờ của upstream) | 510 s | khoảng 490 s | khoảng 15 s | 1–2 s | PASS, cùng số chu kỳ |

## Ưu / nhược

**Verilator, ưu:**
- Mô phỏng nhanh hơn khoảng 30–60 lần. Một mạng MNIST (khoảng 200k chu kỳ) mất khoảng 6–7 phút với Icarus, chỉ vài giây với Verilator.
- Kiểm chặt độ rộng / kiểu như lint; cùng công cụ với lint baseline.
- Upstream đã chuyển sang dùng nó.
- Mở đường cho model lớn (VGG, MobileNet) và các phép quét dài.

**Verilator, nhược:**
- **Mỗi bộ tham số dựng phải biên dịch riêng** (CR, CC, Y, X, PM, `SPARSITY_EN`, DMA, độ sâu bộ đệm…): 3–8 phút, CR 8 còn lâu hơn. Các runner hiện nay biên dịch lại mỗi ca (`force_compile=True`).
- **Chỉ 2 trạng thái**: không có X (`--x-assign/--x-initial fast`). Các lỗi lộ ra dưới dạng X trên Icarus sẽ bị che, ví dụ đọc RAM chưa ghi (#29) hay phân loại "output X → FAIL" của phép quét channel.
- Sóng phải dựng lại với `--trace` (chậm hơn).
- `Force` của cocotb lên tín hiệu nội bộ (ví dụ `OPENEYE_FORCE_RAW_WGHT`) chưa kiểm; việc đọc tín hiệu nội bộ (profiler, probe) thì đã chạy được.
- Thêm một phiên bản công cụ phải giữ (5.044 qua micromamba, lint vẫn 5.020). Phải dùng `-Wno-fatal` vì RTL còn cảnh báo.
- Khi mô phỏng chỉ còn 1–2 s thì **Python (khoảng 15 s mỗi ca) thành phần chậm nhất**. Khi đó các bản tăng tốc Python của upstream (`8137f7b`, `aee6e2c`) mới có ý nghĩa, nhưng phải tự làm mà giữ nguyên bộ sinh ngẫu nhiên.

**Icarus, ưu:** 4 trạng thái (thấy X), biên dịch vài giây, mọi móc testbench và mốc so sánh đều đã kiểm trên nó.

**Icarus, nhược:** chậm (khoảng 510 chu kỳ / s ở CR 2 × CC 2), nên các phép quét mất hàng giờ: bước 1 P1 mất 5,5 giờ, bước 2 mất 3 giờ.

## Đề xuất: không đổi toàn bộ, dùng cả hai

| Loại chạy | Bộ mô phỏng | Vì sao |
|---|---|---|
| Hồi quy (254 test, nhiều cấu hình nhỏ khác nhau) | **Icarus** (giữ làm chuẩn) | Biên dịch theo từng cấu hình sẽ lấn hết lợi của Verilator; cần X để bắt lỗi |
| Mạng đầy đủ (MNIST, Bảng 2 16 cấu hình, model lớn hơn) | **Verilator** | Một lần chạy đã có lợi |
| Phép quét chỉ đổi dữ liệu / biến môi trường trên cùng một cấu hình (số 0, hàm kích hoạt, số channel, seed) | **Verilator**, mỗi cấu hình biên dịch một lần | Ví dụ bước 1 ngày 18/11 (120 lần chạy, 6 cấu hình): khoảng 6 × 3 phút biên dịch + 120 × khoảng 20 s ≈ 1 giờ, thay cho 5,5 giờ |
| Đối chiếu định kỳ | Cả hai trên 12 ca mốc, so từng chu kỳ | Bắt khác biệt giữa hai bộ mô phỏng |

Việc cần làm (hạ tầng kiểm, không sửa RTL; cần bạn đồng ý):
1. Thêm biến `OPENEYE_SIM=verilator` (mặc định vẫn Icarus) trong `test_conv_const` và các runner.
2. Thêm bộ nhớ đệm bản biên dịch theo mã băm của các file `parameters_*.vh` và `regmap_params.vh`, để biên dịch một lần rồi dùng cho nhiều ca; mỗi ca chạy trong thư mục riêng.
3. Dùng mặc định `-CFLAGS -O1`.
4. Kiểm khớp trên 12 ca mốc, MNIST 4 hàm × 2 chế độ, Bảng 3.
5. Ghi rõ trong README_FI: gặp X hoặc cần gỡ lỗi thì quay về Icarus.

## 4. Triển khai và kiểm chứng (2026-11-30)

### Đã làm (chỉ hạ tầng kiểm, không đụng RTL hay mã trong `src/`)

- **`test/cocotb_fpga/sim_backend.py`:**
  - `OPENEYE_SIM` không đặt hoặc bằng `icarus`: chuyển nguyên tham số sang `cocotb_test.simulator.run`, như trước.
  - `OPENEYE_SIM=verilator`:
    - khoá bộ nhớ đệm = SHA-256 của phiên bản Verilator / cocotb, cờ dựng, define, tham số, top, nội dung mọi file nguồn và mọi file `.vh` / `dma_storage.v` sinh ra;
    - bản dựng nằm ở `test/.temp/verilator_cache/<khoá>/` và được dựng một lần; khoá file cho các lần chạy song song;
    - dựng bằng `make -j` (mặc định 8);
    - lần chạy dùng mô hình đã dựng, thư mục làm việc vẫn là thư mục của ca, nên `demo/`, `profile.json` và log nằm đúng chỗ cũ.
- **`test_conv_const.py`:** gọi `sim_backend.install()` lúc import. Các wrapper của các runner khác vẫn bắt được mọi lần gọi.
- **`test/test_sim_backend.py`:** 5 unit test (không mô phỏng):
  - Icarus là mặc định và nhận nguyên tham số;
  - từ chối bộ mô phỏng lạ;
  - `install` gọi nhiều lần vẫn như một;
  - khoá đổi khi RTL, tham số hay cờ đổi, và không đổi khi chỉ khác thư mục chạy;
  - dựng một lần, chạy hai lần.

### 12 ca mốc (`tools/run_profile.py --jobs 4 --compare doc/perf/baseline_2026-11-18`)

Kết quả: **12 / 12 PASS, giống hệt baseline Icarus** ở mọi pha. 144 dòng bảng (chu kỳ và word DMA) đều thay đổi 0; xem `baseline12_cold.md` và `baseline12_warm.md`.

| Ca | Icarus (22/11, 4 job) | Verilator, bộ nhớ đệm trống | Verilator, dùng lại bản dựng |
|---|---:|---:|---:|
| 6 layer nhỏ (q32) | 13–22 s | 14–72 s | 12–15 s |
| `8x1_f4_q1024` | 199 s | 334 s (dựng) | 13 s |
| `32x3_f4_q32_dma32` | 18 s | 319 s (dựng) | 13 s |
| 3 layer MNIST | 88 / 167 / 251 s | 85 / 228 / 236 s | 37 / 62 / 57 s |
| `model_mnist16_c2` | 176 s | 59 s | 50 s |
| `model_mnist_real_c2` / `_c1` | 734 / 712 s | 275 / 268 s | **125 / 120 s** |
| **Cả 12 ca, 4 job** | tổng các ca 2.412 s | **603 s** (4 bản dựng, 101–322 s mỗi bản khi dựng song song) | **191 s** |

Đọc bảng:
- Ca nhỏ thì Python (khoảng 12 s) quyết định thời gian, nên hai bộ mô phỏng ngang nhau.
- Ca dài thì Verilator nhanh hơn 4–6 lần, ngay cả khi tính cả thời gian dựng.
- Bản dựng chỉ tốn ở lần đầu cho mỗi bộ tham số.

### Phép quét thật: quét số channel ngày 27/11 (28 lần chạy, 4 job; `sweep_timing.sh`, `compare_sweep.py`)

| | Thời gian | So với tham chiếu `doc/perf/channels_zero_skip_2026-11-27` |
|---|---:|---|
| Icarus (luồng mặc định qua `sim_backend`, không đổi) | **1.158 s** (19,3 phút) | 28 / 28 giống hệt (mọi pha) |
| Verilator, bộ nhớ đệm trống (2 bản dựng sparse / dense, khoảng 238 s mỗi bản, dựng song song) | **483 s** (2,4 lần nhanh hơn) | 28 / 28 giống hệt |
| Verilator, dùng lại bản dựng | **238 s** (4,9 lần nhanh hơn) | 28 / 28 giống hệt |

- Lượt Icarus này cũng xác nhận đường mặc định qua `sim_backend` không đổi gì.
- Với Verilator, mỗi lần chạy mất khoảng 12–15 s, phần lớn là Python sinh dữ liệu, mô phỏng chỉ 1–2 s. Muốn nhanh hơn nữa thì phải tăng tốc Python (ý tưởng của upstream `8137f7b` / `aee6e2c`, tự làm mà giữ nguyên bộ sinh ngẫu nhiên).
- Bộ nhớ đệm: sau khi dựng chỉ giữ file chạy (khoảng 5 MB mỗi cấu hình, thay cho khoảng 285 MB), trừ khi đặt `OPENEYE_VERILATOR_KEEP_OBJ=1`.
- Unit test: 652 PASS (có 5 test mới của `test_sim_backend.py`).

### Cách dùng

```bash
OPENEYE_SIM=verilator venv/bin/python tools/run_profile.py --jobs 4 --compare doc/perf/baseline_2026-11-18
doc/experiments/2026-11-30_verilator/sweep_timing.sh verilator <out dir> 4
```

Mọi runner gọi `test_conv_const._run_conv_const` (các thí nghiệm `doc/experiments/*/test_*.py`, `run_*.py`, `test_profile.py`, `test_activation_rtl.py`, …) đều nhận biến này. Các runner riêng của upstream (`test_single_layers.py`, `test_nets.py`, …) vẫn chạy Icarus.
