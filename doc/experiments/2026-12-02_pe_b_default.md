# Bước D: `pe_b` là PE duy nhất, bỏ `PE.v` (2026-12-02)

Bạn đồng ý ngày 2026-12-02 ("đổi mặc định sang pe_b và bỏ PE.v và bước s3"). Bước này nằm giữa S2 (PE theo khối `pe_b`, `doc/experiments/2026-12-01_s2_6_vivado.md`) và S3 (`doc/experiments/2026-12-02_s3_mixed.md`).

**Kết quả:** `PE_cluster.v` dựng `pe_b` mặc định. `hdl/PE.v` (2.497 dòng, 2 FSM) đã bị xoá; bản cuối nằm ở commit `cba1714`. Các test còn dùng `PE.v` đã được chuyển sang `pe_b`, trừ bench so cạnh nhau (chỉ có ý nghĩa khi còn `PE.v`), nay thay bằng bench `pe_b` so với mô hình.

## 1. Sửa đổi

| Loại | File | Sửa |
|---|---|---|
| RTL | `hdl/PE_cluster.v` | Macro chọn PE: mặc định `pe_b`, còn `USE_PE_SIMPLE` → `PE_simple`; bỏ nhánh `USE_PE_B` (không cần nữa) |
| RTL | `hdl/PE.v` | **Xoá** |
| RTL | `hdl/pe_b.v` | Chú thích đầu file; thêm `localparam IACT_DATA_DATA` (độ rộng word SPad dữ liệu iact, tên của `PE.v`, không sinh phần cứng) vì `test/cocotb_PE/PE_tb.py` đọc nó |
| RTL (debug) | `hdl/debug/PE_IO_debug.v`, `PE_AXI_wrapper.v` | Dựng `pe_b` thay `PE`; `PE_AXI_wrapper` mặc định `SERIAL = 1` (không file nào dùng nó) |
| Python | `src/open_eye/vh_file_creator.py` | Header `parameters_PE.vh` nay chạm (`touch`) `pe_b.v` thay cho `PE.v` khi đổi (bảng `HDL_FILE_BY_MODULE`) |
| Test | `test/cocotb_pe_b/test_pe_b.py`, `tb_pe_b.v`, `pe_b_tb.py` (mới) | Bench `pe_b` một mình: cùng kích thích như bench S2.4, so mọi word đọc ra với mô hình psum Python, và kiểm thời gian từng lượt (mục 3) |
| Test | `test/cocotb_pe_b/test_pe_equiv.py`, `tb_pe_equiv.v`, `pe_equiv_tb.py` | **Xoá** (so `PE.v` cạnh `pe_b`; kết quả còn trong `2026-12-01_s2_4_pe_b.md`) |
| Test | `test/cocotb_PE/` (`pe_test_utils.py`, `Makefile`, `test_PE.py`, `test_PE_dense.py`), `test/cocotb_PE_cluster/` (`pe_cluster_test_utils.py`, `test_PE_CLUSTER_GEMM.py`), `test/Makefile`, `test/PE_dense_tb.v`, `test/PE_sparse_tb.v`, `test/cocotb_parallel/Makefile` | Danh sách nguồn và tên module: `pe_b.v` + 4 khối thay `PE.v`. `test_PE_dense.py` chỉ còn `USE_DSP = 0`, vì `pe_b` chỉ có bộ nhân / cộng thường |
| Test | `test/cocotb_fpga/sim_backend.py`, `conftest.py`, `test/test_sim_backend.py` | `OPENEYE_PE`: không còn gì để chọn. Không đặt, `b` hoặc `pe_b` chạy như cũ (các script S2.5 vẫn chạy); giá trị khác (ví dụ `pe`) dừng lần chạy. 2 unit test cũ thay bằng 1 |
| Công cụ | `tools/lint_baseline/fpga.txt`, `parallel.txt` | Baseline mới (mục 3) |
| Công cụ | `tools/export_vivado.py` | Chú thích và ví dụ của `--define` |

## 2. Những gì mất cùng `PE.v`

- **`SERIAL = 0`:** đường psum song song của `OpenEye_Parallel.v` khi đứng một mình. `pe_b` chỉ có cổng psum nối tiếp (`SERIAL = 1`, bản FPGA), theo thiết kế giao diện ngày 30/11. Đường này chưa bao giờ hoàn thiện: thiếu bộ sinh địa chỉ GLB, testbench `cocotb_parallel` cũ và fail (README mục 5.7). Nay dựng `SERIAL = 0` sẽ dừng ở bước elaboration (`ERROR_pe_b_supports_SERIAL_1_only`).
- **`USE_DSP = 1`:** chỉ một test cũ dùng.
- **Bench so cạnh nhau với `PE.v`** (S2.4) và các probe trong `doc/experiments/` đọc tín hiệu bên trong `PE.v` (`gen_sparse_fsm`, `wght_data_vec` …): chạy lại được ở commit `cba1714` hoặc trước đó.
- **Các lỗi riêng của `PE.v`:** #52 (PM = 4), #54, #55, #56 hết cùng với file.

## 3. Kiểm chứng

| Phép kiểm | Kết quả |
|---|---|
| Unit test Python | **662 PASS** (663 − 2 test `OPENEYE_PE` + 1 test phép chặn mới) |
| Lint `fpga` | **431** (436 − 5 cảnh báo của `PE.v`; dòng UNOPTFLAT của `data_pipeline_wght` chỉ đổi đường dẫn phân cấp `pe.wght_data_handler` → `pe.wght_unit.writer`), 0 mới |
| Lint `parallel` | **29**. Lệnh CI gốc dựng `OpenEye_Parallel` với `SERIAL = 0` mặc định, nay dừng ở phép chặn của `pe_b` (1 dòng Error trong baseline) và thêm 2 cảnh báo độ rộng psum 40 / 20 bit. Thử `-GSERIAL=1` cho ra 19 cảnh báo giả, vì header sinh cho `SERIAL = 0`, nên tôi giữ nguyên lệnh |
| Bench `test_pe_b.py`, (1,1) và (0,0) × 6 seed | **12 / 12 PASS** |
| Test cũ của upstream (`legacy.sh`: `cocotb_PE`, `cocotb_PE_cluster`) | `PE.v` (trước khi đổi): 67 test, **49 PASS / 18 FAIL**. `pe_b`: 66 test (bỏ ca `USE_DSP = 1`), **55 PASS / 11 FAIL** (xem dưới) |
| Hệ thống | Netlist mặc định nay giống hệt bản `OPENEYE_PE=b` đã kiểm ở S2.5: hồi quy 254/254, 12 ca mốc 0 thay đổi, Bảng 3 × 3. Chạy lại cùng S3 trên RTL cuối (`2026-12-02_s3_mixed/verify.sh`, phần A) |

**Bench `pe_b` một mình** (`pe_b_tb.py`): dùng lại kích thích của S2.4 (giao thức cluster, weight từ `conv_wght_encoding`, lượt rỗng, compute trong lúc đọc ra, psum đi qua PE rảnh). Nó kiểm:
- mọi word đọc ra so với mô hình;
- mỗi lượt:
  - số beat bằng số word của các cột của token;
  - số chu kỳ trống không quá mô hình S2.3;
  - beat đầu ở s + 5 (CSC) / s + 2 (dense);
  - WAIT ở L + 1 (CSC) / L − 1 (dense), với L là beat cuối;
  - `psum_ready` lên ở L + 2;
  - ready xuống đúng ở s và lên ở WAIT (CSC: iact ready có thể sớm 1 chu kỳ);
  - lượt rỗng giữ ready thấp 16 chu kỳ, hoặc tới khi việc đọc ra bắt đầu.

Các mốc thời gian này là của `PE.v` (S2.0, S2.4), nên bench giữ được tiêu chí "khớp từng chu kỳ" mà không cần `PE.v`.

**Test cũ của upstream:** các test này dựng PE hoặc PE_cluster và dùng bộ mã hoá CSC riêng của testbench, không phải `conv_wght_encoding` của dự án (bản sửa #22).
- 11 test còn FAIL với `pe_b` đều đã FAIL với `PE.v`, cùng kiểu sai psum:
  - 5 ca tái hiện conv sparse có 40–60 % weight 0 (`doc/test_status_handover.md` mục 4.2);
  - 6 ca GEMM approach 1 / 2.
- 7 test FAIL với `PE.v` nay PASS với `pe_b`: 4 ca conv, 3 ca `test_pe_cluster_weight_sparsity` 40 / 50 / 60 %.
- `test_PE_dense` cần `IACT_DATA_DATA` (đã thêm). Lần đầu nó FAIL vì file `iverilog_dump.v` cũ trong `.temp` vẫn trỏ tới module `PE`; xoá file đó là hết.
- Tôi không tìm tiếp nguyên nhân của 11 ca còn lại: chúng không thuộc luồng của dự án, và `PE.v` cũng sai ở đúng các ca đó.

Kết quả: `2026-12-02_pe_b_default/legacy_pe_v/`, `legacy_pe_b/` (`results.txt`), chạy bằng `legacy.sh`.

**Sự cố khi kiểm:** lần chạy 12 ca mốc đầu tiên (Verilator) bị dừng, vì tôi sửa RTL của S3 trong lúc nó đang dựng. Hai bản dựng của hôm đó trong bộ nhớ đệm Verilator đã bị xoá. 12 ca mốc được chạy lại trên RTL cuối trong `verify.sh` của S3.
