# OpenEye — Tài liệu RTL (thư mục `hdl/`)

Tài liệu này mô tả toàn bộ phần cứng Verilog trong `hdl/`: từng khối làm gì, các khối
nối với nhau ra sao, thuật toán bên trong và đường đi của dữ liệu. Mục tiêu là một dev
mới đọc xong có thể mở bất kỳ file `.v` nào và biết nó nằm ở đâu trong hệ thống.

- Trạng thái RTL được mô tả: nhánh `dev`, RTL thay đổi lần cuối ở commit `71e44a5`
  (bước V2, sửa bug #27). Tài liệu viết ngày 2026-12-12.
- Các số "bug #NN" trong tài liệu và trong comment RTL là số thứ tự bug của fork này
  (ghi trong `doc/experiments/` và `README_FI.md`).
- Tài liệu tiếng Anh cũ hơn của upstream: `doc/OpenEye_FPGA_documentation.md` (có thể
  đã lỗi thời ở nhiều chỗ: PE.v cũ đã bị xoá, pe_b thay thế). Định dạng weight sparse:
  `doc/sparse_weight_encoding.md`.

---

## Mục lục

1. [OpenEye là gì](#1-openeye-là-gì)
2. [Cây phân cấp module](#2-cây-phân-cấp-module)
3. [Danh sách file](#3-danh-sách-file)
4. [Cấu hình: tham số, header sinh ra, define](#4-cấu-hình-tham-số-header-sinh-ra-define)
5. [Quy ước chung](#5-quy-ước-chung)
6. [Thuật toán](#6-thuật-toán)
7. [Mô tả từng khối](#7-mô-tả-từng-khối)
8. [Luồng dữ liệu](#8-luồng-dữ-liệu)
9. [Tiến trình một layer từ đầu đến cuối](#9-tiến-trình-một-layer-từ-đầu-đến-cuối)
10. [Synthesis và tài nguyên](#10-synthesis-và-tài-nguyên)
11. [Những điểm dễ nhầm / hạn chế đã biết](#11-những-điểm-dễ-nhầm--hạn-chế-đã-biết)

---

## 1. OpenEye là gì

OpenEye là bộ tăng tốc suy luận CNN 8 bit (int8) trên FPGA, theo kiến trúc Eyeriss v2:

- **Mảng PE theo dataflow row-stationary**: mỗi PE giữ một hàng kernel và tính một hàng
  tổng riêng phần (psum) của output; các PE cùng cột cộng dồn psum theo chiều dọc.
- **Phân cấp hai mức**: `CLUSTER_ROWS × CLUSTER_COLUMNS` cluster, mỗi cluster là mảng
  `NUM_GLB_WGHT (= 3) hàng × NUM_GLB_PSUM (= 4) cột` PE. Cấu hình mặc định 2×2 cluster
  = 48 PE, mỗi PE có `PARALLEL_MACS = 2` bộ nhân → 96 MAC.
- **Mạng router giữa các cluster** cho iact, weight và psum (giống NoC của Eyeriss v2),
  cấu hình theo từng layer.
- **Sparse**: bỏ số 0 trong activation (iact) và trong weight (định dạng CSC), PE chỉ
  nhân các cặp khác 0. Có thể build dense, hoặc cho từng layer chọn dense lúc chạy.
- **Một cổng DMA 64 bit vào, một cổng 64 bit ra** (handshake data/enable/ready). Host
  (driver Python, hoặc CPU ARM trên board) gửi cho mỗi layer: thanh ghi cấu hình, cấu hình
  router, iact, weight, bias, tham số lượng tử, (bảng activation).
- **Kết quả** của layer hoặc được gửi ra DMA, hoặc được lượng tử hoá + activation rồi
  **ghi ngược thẳng vào bộ đệm iact** làm input cho layer sau (không đi qua host).
- Có max-pooling 2×2 chạy trên bộ đệm iact.
- Tần số: đạt 250 MHz (chu kỳ 4 ns) trên Zynq UltraScale+ ZU7EV sau place & route.

Phần mềm đi kèm (`src/open_eye/`, `test/`) chia layer thành các "lượt tính", tính tất cả
các trường cấu hình (vòng lặp, giới hạn, địa chỉ…) và đóng gói thành luồng DMA. Phần cứng
gần như không tự suy luận gì: nó chạy các bộ đếm theo đúng các giới hạn host gửi xuống.

---

## 2. Cây phân cấp module

```
OpenEye_FPGA                         top: DMA, các bộ đệm lớn, FSM điều khiển layer
├── RST_SYNC                         đồng bộ reset (2 FF)
├── dma_storage                      thanh ghi dịch chứa ~114 trường cấu hình layer (file SINH RA)
├── router_configurator              giải mã mode router từ DMA, điều khiển psum_choose
├── BUFFER_A[IACT_RAM_CELLS] : RAM_SP            bộ đệm iact của layer (64 bit/ô)
├── IACT_CONVERTER_X/Y[cc][cr] : iact_stream_constructor   (mỗi cluster một cái)
│   └── RAM_SP (NUM_GLB_IACT bank)                RAM iact riêng của cluster
├── wght_buffer : RAM_SP ("ultra" = URAM)         bộ đệm weight của layer
├── PSUM_RAM_X/Y/GLB : RAM_SP                     bộ đệm psum/bias/kết quả
├── psum_pipeline                    FSM psum: bias → mảng PE → bộ đệm → DMA / ghi ngược
│   ├── quantization_unit[TRANS_WORDS]
│   └── activation_table             bảng activation 256×8 (act_mode 2)
├── ring_buffer_pipelined            hàng đợi vòng cho max-pooling
│   └── RAM_DP
└── OpenEye_Parallel                 lõi tính: lưới cluster + FSM phát cấu hình cho PE
    ├── pass_sequencer               chỉ khi PASS_OVERLAP ≠ 0: quyết định lúc bắt đầu lượt kế tiếp
    └── OpenEye_Cluster[cc][cr]
        ├── GLB_cluster              SERIAL=1: chỉ đi thẳng (không có RAM)
        ├── router_iact[NUM_GLB_IACT]   (trừ khi chỉ có 1 cluster)
        ├── router_wght[NUM_GLB_WGHT]   (trừ khi CLUSTER_COLUMNS = 1)
        ├── router_psum[NUM_GLB_PSUM]   (trừ khi CLUSTER_ROWS = 1)
        ├── delay_cluster[NUM_GLB_PSUM] trễ 22 tầng trên đường PE → GLB psum
        └── PE_cluster               mảng NUM_GLB_WGHT × NUM_GLB_PSUM PE
            ├── mux2 / demux2        chọn nguồn psum cho hàng PE dưới cùng
            └── pe_b[i][j]           (hoặc PE_simple nếu define USE_PE_SIMPLE)
                ├── mux_iact         chọn 1 trong NUM_GLB_IACT luồng iact (iact_choose)
                ├── pe_ctrl          FSM của PE, giải mã cấu hình
                ├── pe_iact_unit     ghi/đọc SPad iact
                │   ├── data_pipeline_iact
                │   └── SPad_SP ×2  (địa chỉ, dữ liệu); PASS_OVERLAP ≠ 0: SPad_DP ×1 (dữ liệu, hai ngăn)
                ├── pe_wght_unit     ghi/đọc SPad weight (CSC hoặc dense)
                │   ├── data_pipeline_wght
                │   └── SPad_SP ×2; PASS_OVERLAP ≥ 2: SPad_DP ×2 (hai ngăn)
                └── pe_mac_unit      PARALLEL_MACS làn nhân-cộng + SPad psum
                    ├── multiplier, adder (mỗi làn)
                    ├── SPad_DP (psum)
                    └── adder_tree   cộng các làn khi đọc ra
```

---

## 3. Danh sách file

| File | Module | Vai trò | Dùng trong cây FPGA? |
|---|---|---|---|
| `OpenEye_FPGA.v` | OpenEye_FPGA | Top: DMA, FSM layer, bộ đệm iact/weight/psum, pooling, ghi ngược | Có (top) |
| `OpenEye_Parallel.v` | OpenEye_Parallel | Lưới cluster, FSM phát 3 word cấu hình cho mọi PE, FSM tính | Có |
| `pass_sequencer.v` | pass_sequencer | Ba cờ (iact, weight, psum) quyết định lúc bắt đầu lượt kế tiếp của layer chồng lượt | Khi `PASS_OVERLAP ≠ 0` |
| `OpenEye_Cluster.v` | OpenEye_Cluster | Một cluster: PE_cluster + GLB + router + delay | Có |
| `PE_cluster.v` | PE_cluster | Mảng 3×4 PE, nối iact/weight/psum giữa các PE | Có |
| `pe_b.v` | pe_b | PE mặc định (sparse/dense, PARALLEL_MACS làn) | Có |
| `pe_ctrl.v` | pe_ctrl | FSM và giải mã cấu hình của PE | Có |
| `pe_iact_unit.v` | pe_iact_unit | Ghi SPad iact, phát luồng token iact | Có |
| `pe_wght_unit.v` | pe_wght_unit | Ghi SPad weight, đọc theo cột CSC hoặc dense, phát "beat" | Có |
| `pe_mac_unit.v` | pe_mac_unit | Nhân-cộng, SPad psum, forwarding, đọc psum ra | Có |
| `data_pipeline_iact.v` | data_pipeline_iact | Tách word iact, bỏ số 0, ghi 2 SPad iact | Có |
| `data_pipeline_wght.v` | data_pipeline_wght | Tách word weight, ghi 2 SPad weight (CSC) | Có |
| `GLB_cluster.v` | GLB_cluster | Global buffer của cluster (SERIAL=1: đi thẳng) | Có |
| `router_iact.v` | router_iact | Router iact 4 cổng, mode 6 bit | Có |
| `router_psum.v` | router_psum | Router psum 3 cổng, mode 3 bit | Có |
| `router_wght.v` | router_wght | Router weight ngang, mode 1 bit | Có |
| `delay_cluster.v` | delay_cluster | Trễ cố định 22 tầng | Có |
| `iact_stream_constructor.v` | iact_stream_constructor | Nhận iact từ bộ đệm, lưu RAM riêng, phát luồng iact cho cluster | Có |
| `psum_pipeline.v` | psum_pipeline | FSM psum: nạp bias, thu kết quả, xuất DMA, lượng tử + ghi ngược | Có |
| `router_configurator.v` | router_configurator | Giải mã mode router, sinh psum_choose | Có |
| `dma_storage.v` | dma_storage | Thanh ghi cấu hình layer | **Bản trong git đã cũ**, flow dùng bản sinh ra (mục 4.2) |
| `quantization_unit.v` | quantization_unit | Lượng tử psum → int8 + clamp/Leaky | Có |
| `activation_table.v` | activation_table | Bảng tra activation 256 entry | Có |
| `ring_buffer_pipelined.v` | ring_buffer_pipelined | FIFO vòng trên RAM_DP cho pooling | Có |
| `RAM_SP.v`, `RAM_SP_generic.v` | RAM_SP(_generic) | RAM 1 cổng, đọc có thanh ghi | Có |
| `RAM_DP.v`, `RAM_DP_generic.v` | RAM_DP(_generic) | RAM 1 cổng đọc + 1 cổng ghi | Có |
| `SPad_SP.v`, `SPad_DP.v` | SPad_SP/DP | Scratchpad của PE (RAM với Pipelined=0) | Có |
| `multiplier.v`, `adder.v`, `adder_tree.v` | | Số học có thanh ghi | Có |
| `mux2.v`, `demux2.v`, `RST_SYNC.v` | | Tiện ích | Có |
| `PE_simple.v` | PE_simple | PE dense thay thế (1 MAC/chu kỳ) | Chỉ khi `` `define USE_PE_SIMPLE `` |
| `af_cluster.v` | af_cluster | ReLU pipeline cũ | Không |
| `dsp_unit.v` | dsp_unit | Bọc DSP48 | Không (pe_b yêu cầu USE_DSP=0) |
| `varlenFIFO.v`, `data_pipeline.v` | | Phiên bản cũ | Không |
| `RAM_DP_RW*.v`, `SPad_DP_RW.v` | | RAM 2 cổng đọc/ghi | Không (một số test cocotb_PE cũ dùng) |
| `debug/PE_AXI_wrapper.v`, `debug/PE_IO_debug.v` | | Bọc pe_b để debug trên board | Không |
| `config/regmap.yaml`, `include/regmap_params.vh` | | Regmap cũ (DMA 32 bit, 27 word) | Không (chỉ test `cocotb_parallel` cũ) |
| `lint_waivers.vlt` | | Waiver Verilator cho `tools/lint_check.py` | Lint |

PE cũ `PE.v` đã bị xoá ngày 2026-12-02 (bước D); `pe_b` là PE duy nhất, `PE_simple` là
tuỳ chọn dense.

---

## 4. Cấu hình: tham số, header sinh ra, define

### 4.1 Tham số chính

Các module đọc tham số từ header sinh ra (mục 4.2). Nếu define `USE_INTERNAL_PARAMS`, top
dùng giá trị viết sẵn trong `OpenEye_FPGA.v` (cột "mặc định trong RTL"); flow test và
Vivado dùng header sinh ra (cột "cấu hình baseline", xem `tools/export_vivado.py`).

| Tham số | Mặc định trong RTL | Cấu hình baseline | Ý nghĩa |
|---|---|---|---|
| `CLUSTER_ROWS` × `CLUSTER_COLUMNS` | 2 × 2 | 2 × 2 | Lưới cluster |
| `NUM_GLB_WGHT` | 3 | 3 | Số hàng PE / cluster (= số luồng weight) |
| `NUM_GLB_PSUM` | 4 | 4 | Số cột PE / cluster (= số luồng psum) |
| `NUM_GLB_IACT` | 3 | 1 | Số luồng iact / cluster |
| `PARALLEL_MACS` | 2 | 2 | Số làn nhân trong một PE |
| `DATA_PSUM_BITWIDTH` | 32 | 20 | Độ rộng psum |
| `TRANS_WORDS` | 4 | 8 | Số giá trị psum xử lý song song khi lượng tử / ghi ngược |
| `DMA_BITWIDTH` | 64 | 64 | Độ rộng bus DMA |
| `IACT_RAM_CELLS` | 8 | 4 | Số ô RAM 64 bit của bộ đệm iact (`RAM_CELLS`/8) |
| `BUFFER_WIDTH` | 10 | 12 | Bit địa chỉ bộ đệm iact (độ sâu 2^n) |
| `BUFFER_WIDTH_WGHT` | 13 | 13 | Bit địa chỉ bộ đệm weight (8192 hàng, bug #29) |
| `BUFFER_WIDTH_PSUM` | 14 | 14 | Bit địa chỉ bộ đệm psum |
| `BRANCHES` | 1 | 1 | 2 = bộ đệm iact ping/pong (MSB địa chỉ); 1 = một nửa |
| `QUANT_AMOUNT` | 32 | 32 | Số bộ tham số lượng tử |
| `TRANS_BITWIDTH_IACT` | 24 | 24 | Word iact đến PE = PARALLEL_MACS × 12 bit |
| `TRANS_BITWIDTH_WGHT` | 8 | 24 | Word weight đến PE = PARALLEL_MACS × (8 + 4 overhead) khi weight sparse |
| `SPARSITY_EN` | 1 | 1 | Bật sparse (đặt cả hai cờ dưới) |
| `IACT_SPARSITY_EN` / `WGHT_SPARSITY_EN` | = SPARSITY_EN | 1 / 1 | Sparse riêng cho iact / weight (4 tổ hợp đều build được) |
| `SPARSITY_RUNTIME_EN` | 0 | 0 | 1 = từng layer được chọn dense lúc chạy |
| `PASS_OVERLAP` | 0 | 0 | 1 = layer Conv gửi iact của lượt sau trong lúc lượt trước đang tính; 2 = gửi cả weight, và lượt sau bắt đầu ngay khi các PE rảnh (mục 7.6); 0 = như cũ |
| `STRIDE_ENABLED` | 1 | 1 | Hỗ trợ stride > 1 (+~155 LUT) |
| `BIAS_PER_FILTER_EN` | 1 | 1 | Bias theo filter (bảng bias + tái tạo bias) |
| `CHANNEL_CYCLE_WIDTH` | 10 | 10 | Độ rộng bộ đếm kênh (đến 1023 vòng kênh) |
| `IACT_BUFFER_ADDR_WIDTH` | 13 | 13 | Bit địa chỉ RAM iact trong constructor |
| `SERIAL` | 1 | 1 | 1 = GLB đi thẳng, PE nhận dữ liệu nối tiếp |
| `MAX_POOLING` / `AVERAGE_POOLING` | 1 / 0 | 1 / 0 | Phần cứng pooling |
| `TRANSMISSIONS` | (sinh ra) | 14 | Số word DMA 64 bit của khối thanh ghi cấu hình |

Kích thước SPad trong mỗi PE (tham số của `PE_cluster`): iact địa chỉ 9 entry, iact dữ
liệu 16 entry × 12 bit, weight địa chỉ 64 entry, weight dữ liệu 192 word, psum 32 entry ×
`DATA_PSUM_BITWIDTH`.

### 4.2 Các file sinh ra (không có trong git)

Bốn header và một module được Python sinh ra cho từng cấu hình:

| File | Sinh bởi | Dùng ở |
|---|---|---|
| `parameters_FPGA.vh` | `src/open_eye/vh_file_creator.py` | `OpenEye_FPGA.v` |
| `parameters_PE_cluster.vh` | như trên | `PE_cluster.v` |
| `parameters_PE.vh` | như trên | `pe_b.v` |
| `regmap_params.vh` | `src/open_eye/generator.py` từ `test/cocotb_fpga/regmap.yaml` | `dma_storage.v` |
| `dma_storage.v` | như trên | top |

Các test runner (`test/cocotb_fpga/...`) và `tools/export_vivado.py` gọi các generator này
với cùng cấu hình (đọc từ biến môi trường). **`hdl/dma_storage.v`, `hdl/config/regmap.yaml`
và `hdl/include/regmap_params.vh` là bản cũ** (DMA 32 bit, 27 word): `export_vivado.py`
bỏ `hdl/dma_storage.v` và thay bằng bản sinh ra. Muốn thêm/bớt trường cấu hình thì sửa
`test/cocotb_fpga/regmap.yaml`.

### 4.3 Define

| Define | Tác dụng |
|---|---|
| `USE_INTERNAL_PARAMS` | Top dùng tham số viết sẵn thay vì `parameters_FPGA.vh` |
| `USE_PE_SIMPLE` | `PE_cluster` dùng `PE_simple` thay cho `pe_b` |
| `SYNTHESIS` | Tắt các khối chỉ dành cho mô phỏng (kiểm tra, `$display`) |
| `NO_TRACE` | Tắt dump waveform |
| `OPENEYE_RAM_SPECIFIC` | `RAM_SP`/`RAM_DP` dùng bản RAM riêng của công nghệ thay cho `*_generic` |
| `OPENEYE_RST_SYNC_TRANSPARENT` | `RST_SYNC` cho reset đi thẳng (dùng trong một số mô phỏng) |

Vivado dùng `SYNTHESIS` + `NO_TRACE`.

---

## 5. Quy ước chung

### 5.1 Handshake data / enable / ready

Mọi luồng (DMA, iact, weight, psum, giữa router, vào/ra PE) dùng ba tín hiệu:

- `data`: dữ liệu,
- `enable`: bên gửi có dữ liệu hợp lệ (tương đương `valid`),
- `ready`: bên nhận sẵn sàng.

Một word được truyền ở chu kỳ có `enable & ready`. Phần lớn chỗ nhận gộp `ready` của
nhiều đích bằng AND (ví dụ `pe_iact_ready[g]` = AND trên mọi PE của cluster), nên một PE
chậm sẽ giữ cả luồng.

DMA vào: `data_dma_i[63:0]`, `enable_dma_i`, `ready_dma_o`. DMA ra: `data_dma_o[63:0]`,
`enable_dma_o`, `ready_dma_i`, và `last_data_o` đánh dấu word cuối của layer.

### 5.2 Clock và reset

Một miền clock `clk_i`. Reset ngoài `rst_ni` (tích cực mức thấp) qua `RST_SYNC` (2 FF,
assert bất đồng bộ, nhả đồng bộ). Phần lớn thanh ghi reset bất đồng bộ
(`always @(posedge clk_i, negedge rst_n)`).

### 5.3 Độ trễ RAM

- `RAM_SP_generic` / `RAM_DP_generic`: đọc qua thanh ghi → dữ liệu có sau **1 chu kỳ**;
  `Pipelined=1` thêm thanh ghi ra → **2 chu kỳ**. Các bộ đệm lớn (iact, weight, psum,
  RAM của constructor) dùng `Pipelined=1`.
- `SPad_SP` / `SPad_DP`: bọc RAM với `Pipelined=0` → đọc 1 chu kỳ.
- Có `(* ram_style = RamStyle *)` để chọn BRAM/URAM/LUTRAM; bộ đệm weight dùng `"ultra"`.

### 5.4 Cách đánh chỉ số các bus gộp

Các bus nhiều cluster được nối phẳng thành vector dài; hai thứ tự khác nhau đang cùng
tồn tại, cần để ý:

- iact theo **cột trước** (column-major): `cc*CLUSTER_ROWS*NUM_GLB_IACT + cr*NUM_GLB_IACT + g`
- psum theo **hàng trước** (row-major): `cr*CLUSTER_COLUMNS*NUM_GLB_PSUM + cc*NUM_GLB_PSUM + g`
- mode router psum/weight khi giải mã từ DMA: `cc*CLUSTER_ROWS*N + cr*N + g`

(`cc` = cột cluster, `cr` = hàng cluster, `g` = chỉ số luồng/GLB trong cluster.)
Trong `PE_cluster`, PE (cột `i`, hàng `j`) có chỉ số `i + j*PE_COLUMNS`.

---

## 6. Thuật toán

### 6.1 Dataflow row-stationary

Với tích chập 2D, hàng output `y` = Σ theo hàng kernel `r` của (hàng kernel `r`) ⊛ (hàng
input `y*stride + r`). OpenEye ánh xạ:

```
                 cột PE 0      cột PE 1      cột PE 2      cột PE 3
                 (output y0)   (output y0+1) (output y0+2) (output y0+3)
hàng PE 0  ──W0→ [W0 ⊛ I0]    [W0 ⊛ I1]     [W0 ⊛ I2]     [W0 ⊛ I3]   → psum ra (hàng 0)
hàng PE 1  ──W1→ [W1 ⊛ I1]    [W1 ⊛ I2]     [W1 ⊛ I3]     [W1 ⊛ I4]        ↑
hàng PE 2  ──W2→ [W2 ⊛ I2]    [W2 ⊛ I3]     [W2 ⊛ I4]     [W2 ⊛ I5]        ↑ cộng dồn
                    ↑ psum vào (bias hoặc psum từ cluster bên dưới)
```

- **Hàng PE `j`** nhận weight của **hàng kernel `j`** (luồng weight `j`, phát chung cho
  cả hàng).
- **Cột PE `i`** tính **hàng output `i`** của nhóm hàng đang xử lý.
- PE (`pec`, `per`) cần hàng input `pec*stride + per + row_offset` (I0, I1, … ở trên):
  các PE trên cùng một đường chéo dùng cùng một hàng input. `iact_stream_constructor`
  phát mỗi hàng input trên một trong `NUM_GLB_IACT` luồng và gửi kèm `iact_choose`
  cho từng PE để PE biết lấy luồng nào (giá trị `NUM_GLB_IACT` = "không lấy luồng nào").
- **psum cộng dồn từ dưới lên**: hàng PE dưới cùng nhận psum ban đầu (bias, hoặc psum từ
  cluster bên dưới), cộng phần của mình rồi chuyển lên hàng trên; hàng 0 đưa kết quả ra
  khỏi cluster.
- Kernel cao hơn 3 hàng, hoặc cần nhiều hàng output hơn, được chia cho nhiều hàng cluster
  (psum nối dài qua cluster, mục 8.3) hoặc nhiều lượt tính (bias của lượt sau = kết quả
  lượt trước, đọc lại từ bộ đệm psum).
- Trong mỗi PE, dữ liệu là **một đoạn hàng input × `c0` kênh** và **`m0` filter**; PE
  tính `m0` psum cho mỗi vị trí output của đoạn đó (gọi là 1 "pass").
- Lớp fully connected (FC/Dense) dùng cùng phần cứng: weight đi ở chế độ "raw" (không
  CSC), chỉ cột PE 0 nhận iact (`iact_choose` các cột khác = không), mọi cluster được
  bật.

### 6.2 Định dạng iact sparse (trong PE)

Word iact đến PE rộng `TRANS_BITWIDTH_IACT` = 24 bit = 2 slot 12 bit, mỗi slot mang một
giá trị 8 bit. `data_pipeline_iact` tách từng slot:

- **SPad dữ liệu iact** (16 entry × 12 bit): mỗi entry = `{tag 4 bit, giá trị 8 bit}`;
  tag = vị trí của giá trị trong nhóm `c0` (bộ đếm truyền). Giá trị 0 bị **bỏ**
  (trừ khi dense).
- **SPad địa chỉ iact** (9 entry): sau mỗi nhóm `c0` vị trí, ghi **số entry khác 0
  cộng dồn**. Như vậy nhóm `k` nằm ở `[A[k-1], A[k])` của SPad dữ liệu.

Khi dense (`!IACT_SPARSITY_EN`, hoặc layer chọn dense lúc chạy) mọi giá trị đều được ghi
và SPad địa chỉ không dùng: số token = `c0 × iact_addr_max`.

### 6.3 Định dạng weight CSC (trong PE)

Weight của một PE được lưu theo **cột** (mỗi cột = một giá trị iact / một kênh-vị trí,
mỗi hàng = một filter trong `m0`):

- **SPad dữ liệu weight** (192 word): mỗi word có `PARALLEL_MACS` entry, mỗi entry
  `{overhead 4 bit, weight 8 bit}`; overhead = **số số 0 bị bỏ trước entry này** trong
  cột. Từ overhead, PE tính lại chỉ số filter (= địa chỉ psum).
- **SPad địa chỉ weight** (64 entry): `A[c]` = word kết thúc của cột `c`; cột `c` chiếm
  word `[A[c-1], A[c])`. Cột toàn 0 có `A[c] = A[c-1]` và không sinh phép tính nào.
- `data_pipeline_wght` sửa overhead khi một word vượt qua biên cột (biên filter
  `m0`, giá trị `filters_w = 0` nghĩa là 16).

Chế độ khác:

- **Raw** (FC, hoặc layer dense trên phần cứng CSC): word weight không mang overhead,
  được ghi nguyên. Trong phần cứng CSC, top mở rộng mỗi weight 8 bit thành slot 12 bit
  (`gen_wght_row_runtime`) trước khi ghi vào bộ đệm weight.
- **Dense** (`!WGHT_SPARSITY_EN`): weight xếp liên tục, mỗi cột có `wpc` word; địa chỉ
  psum = `k × PARALLEL_MACS + p`.

### 6.4 Bốn tổ hợp sparse và chọn theo layer

`(IACT_SPARSITY_EN, WGHT_SPARSITY_EN)` ∈ {(1,1), (1,0), (0,1), (0,0)} đều build được
(bước S1). PE `pe_b` có 4 đường đọc tương ứng: CSC theo token iact, dense nhảy cột
(`JUMP`: weight dense + iact sparse, cột bắt đầu ở `col × wpc`), dense liên tục, và
dense-dense đếm beat cố định.

Với `SPARSITY_RUNTIME_EN = 1`, hai trường cấu hình `layer_iact_dense`,
`layer_wght_dense` cho phép từng layer chạy dense trên phần cứng sparse. Hai cờ này đi
vào PE qua word cấu hình (bit 17 và bit 8 của `stream_data`, mục 7.12).

### 6.5 PAGU — bộ sinh địa chỉ lập trình được

Nhiều chỗ dùng cùng một mẫu: các bộ đếm lồng nhau, mỗi mức có `limit` và `inc`; mức
trong tràn thì mức ngoài tăng; địa chỉ = tổng các `counter × inc` (hoặc tích luỹ).
Host tính sẵn `limit`/`inc` cho từng layer.

| Nơi dùng | Số mức | Trường cấu hình |
|---|---|---|
| Đọc RAM iact trong constructor | 5 | `iact_read_limit_0..4`, `iact_read_inc_0..4` |
| Ghi RAM iact trong constructor | 3 | `iact_write_limit_0..2`, `iact_write_inc_0..2` |
| Chọn cluster khi ghi ngược psum | 4 | `psum_pagu_cs_limit_0..3`, `psum_pagu_cs_inc_0..3` |
| Địa chỉ bộ đệm psum khi ghi ngược | 5 | `psum_pagu_loop_limit_0..4`, `psum_pagu_addr_inc_0..4` |

### 6.6 Lượng tử hoá và activation

Mỗi kết quả psum (`DATA_PSUM_BITWIDTH` bit, có dấu) được đổi về int8 trong
`quantization_unit` (3 tầng pipeline):

```
sum  = psum + offset                       (tầng 1; chọn mant/shift âm nếu Leaky và sum < 0)
prod = mant × sum + round_const            (tầng 2; round_const = 1 << (shift-1) nếu act_round)
q    = clamp(prod >>> shift, act_min, 127) (tầng 3)
act_min = quant_clamp_low ^ 0x80           (0 = ReLU, -128 = không clamp …)
```

- `mant` 25 bit, `shift` (exp) 7 bit, `offset` 8 bit; một bộ tham số = 40 bit, nhận
  `QUANT_AMOUNT = 32` bộ qua DMA (`QUANT_TRANS_CYCLES = ⌈32×40/64⌉ = 20` word).
  Bố cục trong `quant_reg`: `{mant, exp, offset}` (offset ở bit thấp).
- Leaky ReLU: `act_neg_mant`, `act_neg_shift` dùng cho giá trị âm.
- `act_mode = 2`: sau lượng tử, tra **`activation_table`** (256 entry × 8 bit, chỉ số =
  giá trị + 128) — dùng cho SiLU, hard-swish… Bảng nạp ở trạng thái `GET_ACTIVATION`;
  `act_keep_table = 1` giữ bảng cũ, không nạp lại.
- **Lưu ý**: chỉ số bộ tham số `current_filter` trong `psum_pipeline` luôn bằng 0, nên
  thực tế mọi kênh dùng bộ tham số 0 (lượng tử theo tensor). Bias theo filter được xử lý
  riêng (mục 6.8).

### 6.7 Max-pooling 2×2

Pooling là một "layer" riêng chạy trên bộ đệm iact (sau khi layer trước đã ghi ngược):

- Một lượt = 2 hàng input × 4 kênh → 1 hàng output × 4 kênh.
- `MAXPOOLING_READ` (W + 1 chu kỳ, W = chiều rộng input): mỗi chu kỳ đọc một word 64 bit
  = 2 pixel cạnh nhau × 4 kênh, lấy max theo chiều ngang (so sánh từng byte có dấu).
  Hàng trên: max ngang được ghi vào `ring_buffer_pipelined` (dài một hàng output,
  `limit = psum_size_x - 1`). Hàng dưới: max ngang được so với giá trị đọc ra từ ring
  buffer → max 2×2, giữ trong `pooling_regs` (khởi tạo -128).
- `MAXPOOLING_SEND` (W/2 chu kỳ): đẩy mỗi chu kỳ một pixel output (4 kênh = 32 bit) vào
  thanh ghi dịch, cứ 8 lần đẩy thì ghi một hàng `BUFFER_A`. Pixel đệm cuối hàng ghi 0
  (không phải -128) để layer sau thấy đúng bố cục.
- `MAXPOOLING_WAIT`: 3 chu kỳ khôi phục địa chỉ đọc rồi quay lại `MAXPOOLING_READ`.
- Số chu kỳ ≈ (H/2) × (C/4) × (1,5·W + 4); pooling không dùng mảng PE, constructor hay
  FSM psum.
- Chiều rộng 2 và 4 pixel dùng đường bypass của ring buffer (bug #27); chiều rộng lẻ
  (#57) và > 64 bị chặn ở phần mềm.

### 6.8 Bias theo filter

Với `BIAS_PER_FILTER_EN = 1`, host gửi một bảng bias (mỗi filter một giá trị) thay vì một
bias cho mỗi vị trí output. `psum_pipeline` giữ bảng bias và **tái tạo** giá trị bias
vào bộ đệm psum (`bias_regen`) trong lúc FSM chính tiếp tục chạy, giảm lượng dữ liệu DMA
(MNIST -9,3 %, Table 3 -10 % chu kỳ).

### 6.9 Ghi ngược psum → iact (layer kế tiếp trên chip)

Kết quả trong bộ đệm psum xếp theo **filter** (filter-major). Layer sau cần iact xếp theo
**pixel, rồi kênh** (pixel-major, các kênh liền nhau). `SEND_PSUM_TO_IACT` đọc bộ đệm
psum theo PAGU, lượng tử `TRANS_WORDS` giá trị song song, và top chuyển vị chúng trong
`RECEIVE_PSUMS_TO_IACT`: gom nhóm `WRITEBACK_CHANNELS = 4` kênh của một pixel, dịch vào
word 64 bit, ghi vào các ô `BUFFER_A`. Pixel đệm (vượt `psum_size_x`) bị bỏ. FC giữ thứ
tự filter (bug #41c).

---

## 7. Mô tả từng khối

### 7.1 `OpenEye_FPGA` — top

**Cổng**: `clk_i`, `rst_ni`, DMA vào (`data_dma_i`, `enable_dma_i`, `ready_dma_o`), DMA ra
(`data_dma_o`, `enable_dma_o`, `ready_dma_i`, `last_data_o`). Dữ liệu vào được thanh ghi
hoá (`data_dma_i_reg`, `enable_dma_i_reg`) trước khi dùng.

**FSM chính** (`fsm_current_state`, 4 bit):

| Mã | Trạng thái | Việc làm | Sang |
|---|---|---|---|
| 0 | `IDLE` | Chờ word DMA đầu tiên | 1 |
| 1 | `GET_PARAMETERS` | `TRANSMISSIONS` word đẩy vào thanh ghi dịch `dma_storage`; tiếp theo là bitmap `compute_mask_reg` (1 bit/PE, `CLUSTERS×PES` bit). Kết thúc ở `fsm_cycle == TRANSMISSIONS + (PES*CLUSTERS-1)/64` | 2 |
| 2 | `GET_ROUTER_CONFIG` | `FSM_CEIL_IACT/WGHT/PSUM_RTR_CCLS` word mode router (giải mã trong `router_configurator`) | 3; 4 nếu `skipIact`; 6 nếu pooling |
| 3 | `GET_IACT` | Word iact gom qua thanh ghi dịch, ghi đồng thời vào mọi ô `BUFFER_A`; số word = `trans_cycles_iact` | 4 |
| 4 | `GET_WGHT` | Word weight gom thành một hàng `TRANS_BITWIDTH_WGHT × CLUSTERS × NUM_GLB_WGHT` bit, ghi `wght_buffer` | 5 |
| 5 | `GET_BIAS` | Dữ liệu đi vào `psum_pipeline` (bộ đệm psum / bảng bias); kết thúc khi `fsm_psum_cycle == trans_cycles_psum - 1` | 6 |
| 6 | `GET_QUANTIZE` | 20 word vào `quant_reg` | 15 (act_mode 2 và chưa giữ bảng), 12 (pooling), 7 |
| 7 | `START_CONVERTER` | Chờ mọi `iact_converter_ready` | 8 |
| 8 | `CONVERT_IACT` | Đọc `BUFFER_A`, phát iact (có padding, stride) đến các constructor; dừng ở `iact_glb_writing_cycles` | 9 |
| 9 | `WAIT_CYCLE` | Chờ 64 chu kỳ, bật `send_data_reg` (bắt đầu gửi weight + tính) | 10 nếu `send_data_out`, ngược lại 11 |
| 10 | `WAIT_FOR_RESULTS` | Mảng PE tính, `psum_pipeline` gửi kết quả ra DMA; kết thúc khi `last_data_o & enable_dma_o & ready_dma_i` | 1 |
| 11 | `RECEIVE_PSUMS_TO_IACT` | Nhận giá trị đã lượng tử, chuyển vị, ghi vào `BUFFER_A` | 1 |
| 12 | `MAXPOOLING_READ` | Đọc cửa sổ 2×2, max chạy | 13 |
| 13 | `MAXPOOLING_SEND` | Ghi kết quả pooling vào `BUFFER_A` | 14 (còn lượt) hoặc 1 (lượt cuối) |
| 14 | `MAXPOOLING_WAIT` | 3 chu kỳ khôi phục địa chỉ đọc giữa các lượt | 12 |
| 15 | `GET_ACTIVATION` | 2048/64 = 32 word vào `activation_table` | 7 |

**Các process chính** (theo thứ tự trong file):

1. Bộ đếm chu kỳ: `current_cycle`, `iact_cycle_count`, các xung `single_iteration`,
   `single_iteration3` dùng để nhịp các vòng kênh / vòng hàng.
2. Phân phối tham số cho constructor: thanh ghi 38 bit
   `{row_offset[37:32], x[31:24], y[23:16], size_x[15:8], channel[7:0]}` cho từng cluster.
3. `en_store`: theo `conv_array_reg` xoay vòng để chọn cluster nào lưu đoạn iact đang
   phát; FC bật mọi cluster.
4. Gửi weight: sau `send_data_reg`, `wght_buffer_rd_addr` tăng mỗi chu kỳ, dừng khi
   `fsm_sending_cycle > wghts_per_pe + 1`; `wght_enable_i_reg` là mask theo hàng PE;
   `compute_reg` được phát khi `current_cycle == 0` (FC có `fc_compute_pending` khi
   `NUM_GLB_IACT < NUM_GLB_WGHT`).
5. Ghi ngược psum → iact và pooling (mục 6.7, 6.9).

**Bộ nhớ của top**:

| Tên | Kiểu | Kích thước (baseline) | Vai trò |
|---|---|---|---|
| `BUFFER_A[k]` | `RAM_SP`, Pipelined | `IACT_RAM_CELLS` ô × 64 bit × 2^`BUFFER_WIDTH` (baseline 4 × 64 × 4096, Vivado đặt vào URAM) | iact của layer (từ DMA hoặc ghi ngược) |
| `wght_buffer` | `RAM_SP`, URAM | (`TRANS_BITWIDTH_WGHT × CLUSTERS × NUM_GLB_WGHT`) bit × 8192 | weight của layer, mỗi hàng = 1 word cho mọi hàng PE của mọi cluster |
| `PSUM_RAM_X/Y/GLB` | `RAM_SP`, Pipelined | `CLUSTERS × ⌈NUM_GLB_PSUM/2⌉` khối × 2·`DATA_PSUM` bit × 2^14 | bias, psum trung gian, kết quả |

**Khối con**: `dma_storage`, `router_configurator`, `psum_pipeline`,
`ring_buffer_pipelined`, `iact_stream_constructor` (mỗi cluster), `OpenEye_Parallel`.
Khi nối `OpenEye_Parallel`: `raw_wght_i = fully_connected | gemm_mode`,
`iact_dense_i`/`wght_dense_i` = cờ dense lúc chạy, `ready` của luồng iact = AND của mọi
constructor.

### 7.2 `dma_storage` — thanh ghi cấu hình layer

Module sinh ra (mục 4.2). Kiến trúc thanh ghi dịch: mỗi word DMA ghi vào sẽ đẩy cả chuỗi
`DMA_BITWIDTH × TRANSMISSIONS` bit sang trái một word; word đầu tiên gửi đi nằm ở tầng
cao nhất. Không có bộ giải mã địa chỉ — các trường chỉ là các lát bit cố định của chuỗi
(vị trí ở `regmap_params.vh`), nên rất ít LUT.

Khoảng 114 trường, nhóm theo chức năng:

- **Hình học layer**: `iact_size_x/y/c`, `psum_size_x/y`, `kernel_size_x/y`,
  `stride_x/y`, `padding_x/y`, `filters`, `fc_size_reg`, `fully_connected_layer`,
  `gemm_mode`, `pooling_mode`, `max_pooling`.
- **Cờ luồng**: `skipIact_reg`, `skipWght_reg`, `skipPsum_reg`, `send_data_out`,
  `store_in_psum`, `bias_per_filter`, `bias_groups`.
- **Số word truyền**: `trans_cycles_iact/wght/psum`, `iact_glb_writing_cycles`,
  `psum_output_words`, `output_cycles`.
- **Vòng lặp tính**: `needed_cycles`, `needed_wght_cycles`, `iact_channel_max_cycles`,
  `needed_psum_storage_cycles_reg`, `needed_x_cls_reg`, `needed_y_cls_reg`,
  `kernels_per_calc`, `y_lines_per_calc`, `iteration_for_kernels`, `used_wght_per_PE`…
- **Constructor / PE**: `iact_channels_per_pe`, `channel_div_trans`,
  `iact_x_line_repetitions_reg`, `iact_x_per_cluster`, `iact_x_add_up`,
  `iact_x_pos_inc`, `start_param_array`, `lower_bound`, `upper_bound`, các PAGU đọc/ghi.
- **psum / ghi ngược**: `fsm_psum_limit`, các PAGU `psum_pagu_*`,
  `iact_channels_per_pe_next_layer`, `choose_iact_buffer_input/output`.
- **Lượng tử / activation**: `psum_q`, `quant_clamp_low`, `act_round`, `act_mode`,
  `act_neg_mant`, `act_neg_shift`, `act_keep_table`.
- **Sparse lúc chạy**: `layer_iact_dense`, `layer_wght_dense`.

Tên chính xác và độ rộng: `test/cocotb_fpga/regmap.yaml`. Phía Python đóng gói bằng
`regmap_pack.py` sinh cùng lúc (có kiểm tra tràn trường, bước V1).

### 7.3 `router_configurator`

- Trong `GET_ROUTER_CONFIG`: giải mã các word DMA thành `router_mode_iact_o`
  (6 bit/router), `router_mode_wght_o` (1 bit), `router_mode_psum_o` (3 bit) cho mọi
  cluster/GLB, và lưu bản sao `router_mode_iact_storage_o`.
- **`psum_choose_i_reg_o`**: chọn hàng cluster nào lấy psum đầu vào từ router (thay vì
  đường trực tiếp từ cluster bên dưới). Sau mỗi `compute_reg`, mẫu bit được dịch qua
  `CLUSTER_ROWS` chu kỳ, cứ `needed_y_cls` hàng cluster thì có một hàng "đầu chuỗi". FC
  chọn hàng cluster cuối cùng ở mọi cột (hàng kết thúc chuỗi, mode 3).
- Nhánh xoay mode router iact/psum giữa các vòng kênh chỉ chạy khi FSM chính ở mã 12
  (comment ghi "Re-Enable at a later stage"; mã 12 hiện là `MAXPOOLING_READ`, lúc mảng
  PE không tính). Trên thực tế **mode router giữ nguyên trong suốt quá trình tính** của
  một layer.

### 7.4 `iact_stream_constructor` — một cái cho mỗi cluster

Nhiệm vụ: lấy phần iact mà cluster của nó cần từ luồng chung (do top phát ở
`CONVERT_IACT`), lưu vào RAM riêng, rồi phát lại nhiều lần theo đúng thứ tự PE cần.

- **RAM riêng**: `NUM_GLB_IACT` bank × `WORD_BITWIDTH/NUM_GLB_IACT` bit, sâu
  2^`IACT_BUFFER_ADDR_WIDTH`, Pipelined, có write mask.
- **FSM ghi** `INIT → GET_PARAMETER → WRITE_TO_MEMORY`: nhận thanh ghi tham số 38 bit,
  lọc theo khoảng x (`x_start`, `iact_values_per_cluster_transmit`) để chỉ giữ cột của
  cluster mình; địa chỉ ghi theo PAGU 3 mức; FC xoay bank (`rotate_banks`); trường hợp
  một kênh (`single_channel`, bug #17).
- **FSM mã hoá** `IDLE → ENCODE`: chờ mọi `iact_ready_i` lên rồi đọc RAM theo PAGU 5 mức
  (`rd_addr_0..4`). Bank `r` đọc ở `rd_addr + r*channel_div_trans` (conv). Mỗi chu kỳ
  phát 1 word / luồng và cập nhật `iact_choose_o` cho từng PE theo đường chéo:

  ```
  bank = pec*stride_x + per + row_offset - current_iact_cycle_mod
  iact_choose[pec,per] = bank nếu 0 ≤ bank < NUM_GLB_IACT, ngược lại NUM_GLB_IACT (không lấy)
  FC: mọi PE có pec ≠ 0 nhận NUM_GLB_IACT
  ```

### 7.5 `psum_pipeline` — FSM psum

FSM `fsm_psum_current_state`:

| Mã | Trạng thái | Việc làm |
|---|---|---|
| 0 | `PSUM_IDLE` | Nạp bias vào bộ đệm psum (từ DMA khi `GET_BIAS`; FC và conv đi hai nhánh khác nhau); tái tạo bias từ `bias_table` (`bias_regen`) |
| 1 | `WAIT_TO_SEND_READY_SIGNAL` | Chờ 16 chu kỳ sau khi luồng weight/iact hết `enable`; layer chồng lượt: chờ 14 chu kỳ kể từ xung `compute` của lượt |
| 2 | `CALCULATE_PSUM` | Đọc bộ đệm psum, đưa vào làm `psum_data_i` cho các PE đầu chuỗi (qua router psum); dùng `all_psum_ready` (bug #49: `chain_ready_terms`); `filters + 1` chu kỳ |
| 3 | `PSUM_GET_RESULTS` | Ghi `psum_data_o` từ mảng PE (sau `delay_cluster`) vào bộ đệm; `storage_cycles`, `psum_buffer_addr_storage += filters`; lặp đến `needed_cycles` |
| 4 | `WAIT_FOR_SENDING_RESULTS` | Chờ top sẵn sàng xuất |
| 5 | `PSUM_SEND_RESULTS` | Xuất ra DMA, mỗi beat `PSUM_OUTPUT_WORDS` (= 2 khi DMA 64 bit) giá trị; FC dùng `psum_readout_src`; `last_data_o` khi đủ `output_words` |
| 6 | `SEND_PSUM_TO_IACT` | Ghi ngược: PAGU 4 mức chọn cluster + PAGU 5 mức địa chỉ; `TRANS_WORDS` bộ `quantization_unit` song song (+ `activation_table` trên các làn ghi ngược); dừng ở `fsm_psum_limit` |

`status_reg_enable` reset toàn bộ FSM. Các sửa lỗi đáng chú ý trong file: #14, #28 (kiểm
tra ready với số GLB lẻ), #36 (độ rộng đọc ra), #49.

### 7.6 `OpenEye_Parallel` — lõi tính

- Thanh ghi hoá mọi cổng vào/ra.
- **FSM cấu hình PE** (`FIRST/SECOND/THIRD_PARAMS`): phát 3 word trên bus `data_stream`
  12 bit đến mọi PE; mỗi PE lấy 9 bit thấp và dịch vào thanh ghi `stream_data` 27 bit
  (word gửi trước nằm ở bit cao):
  - FIRST → bit 26..18: `{raw_wght, x_line_rep, iact_addr_max (= kernel_size_y)}`
  - SECOND → bit 17..9: `{iact_dense, channels_per_pe (c0)}`
  - THIRD → bit 8..0: `{wght_dense, pass_overlap, filters (m0)}` (bit 7 = chồng lượt)
- **FSM tính** `MAIN_IDLE / COMPUTING`: đếm `finished_cycles`; mỗi lượt đặt
  `compute_cluster_i_reg = compute_mask`; ngắt chu kỳ khi
  `cycle_break_counter >= needed_y_cls*2`.
- **Chồng lượt** (`PASS_OVERLAP ≥ 1`, chỉ layer Conv; FC và GEMM giữ đường cũ): iact của lượt
  k+1 được gửi trong lúc lượt k đang tính, vì mỗi PE có hai ngăn SPad iact. Khi đó không còn
  suy ra được "lượt mới" từ `ready` của PE, nên `pass_sequencer` giữ ba cờ, xoá ở mỗi lần bắt
  đầu: iact của lượt đã gửi hết và im lặng `2*needed_y_cls + 1` chu kỳ; weight cũng vậy (hoặc
  chỉ lượt đầu, nếu layer gửi weight một lần); `psum_transmitted` đã lên. Đủ ba cờ thì phát
  xung `compute`, và 2 chu kỳ sau báo `pass_start` cho `OpenEye_FPGA` (Tiến trình 2, 5) và
  `psum_pipeline`. Thiết kế và số đo: `doc/experiments/2026-12-23_p2_design.md`,
  `doc/experiments/2026-12-23_p2_pa1.md`.
- **Bắt đầu sớm** (`PASS_OVERLAP = 2`, `doc/experiments/2026-12-24_p2_pa2.md`): weight cũng có
  hai ngăn nên được gửi cùng lúc với iact. Từ lượt thứ hai của layer, cờ psum được thay bằng
  "mọi PE đã rảnh" (`pes_idle_o` của các cluster: đã hạ xuống từ lần bắt đầu trước và nay lên
  lại), sớm hơn lúc psum về hết bộ đệm tới 24 chu kỳ; `psum_pipeline` vẫn thu psum của lượt k
  trong lúc lượt k+1 tính. Kernel trải trên nhiều hàng cluster (`needed_y_cls > 1`) đổi router
  psum ở đầu lượt nên vẫn chờ `psum_transmitted`.
- **FSM weight** `READY / BUSY`.
- **Lưới cluster** (`gen_x`, `gen_y`):
  - iact: nối ngang vòng tròn tới cluster `(cc+1) % CLUSTER_COLUMNS`, và nối dọc
    trên/dưới;
  - weight: nối ngang;
  - psum: nối dọc. Cổng `dst_bottom` của cluster hàng `cr` nối vào `src_top` của hàng
    `cr+1`; `dst_top` của hàng `cr` nối vào `src_bottom` của hàng `cr-1`. Biên lưới nối 0.
- `SERIAL = 1`: địa chỉ bộ nhớ GLB luôn 0 (GLB đi thẳng).

### 7.7 `OpenEye_Cluster`

Gồm `PE_cluster`, `GLB_cluster`, router và delay:

- `router_iact` × `NUM_GLB_IACT` (không có nếu chỉ 1 cluster).
- `router_wght` × `NUM_GLB_WGHT` (không có nếu `CLUSTER_COLUMNS = 1`).
- `router_psum` × `NUM_GLB_PSUM` (không có nếu `CLUSTER_ROWS = 1`). Cổng:
  `src0` = GLB, `src1` = đầu ra PE (hàng 0), `src2` = từ cluster phía trên;
  `dst0` = `delay_cluster` → ghi GLB, `dst1` = đầu vào PE (hàng dưới cùng),
  `dst2` = xuống cluster phía dưới.
- Đường psum trực tiếp không qua router: `pe_psum_data_i = data_src_bottom_psum`
  (từ cluster bên dưới), `pe_psum_data_o = data_dst_top_psum` (lên cluster bên trên).
- Các cổng `bano`/`af` không dùng (`af_cluster` không được tạo).

### 7.8 `GLB_cluster`

- `SERIAL = 1` (luôn dùng): **không có RAM**, iact/weight/psum đi thẳng. Bộ đệm thật nằm ở
  top (`BUFFER_A`, RAM của constructor, `wght_buffer`, bộ đệm psum).
- `SERIAL = 0`: có `RAM_SP` cho iact/psum nhưng chưa có bộ sinh địa chỉ, chưa được kiểm
  chứng.

### 7.9 Router

**`router_iact`** (mode 6 bit = `{nguồn[1:0], mask đích[3:0]}`):

| | Cổng 0 | Cổng 1 | Cổng 2 | Cổng 3 |
|---|---|---|---|---|
| Nguồn (`mode[5:4]`) | GLB | Bắc | Đông/Tây (ngang) | Nam |
| Đích (`mode[k]`) | PE | Bắc | Đông/Tây | Nam |

Một nguồn được phát đồng thời tới mọi đích có bit bật (multicast). Không cho dữ liệu đi
ngược về cổng nó đến (`e11`, `e22` = 0). `LEFT_CLUSTER` chặn đường ngang ↔ dọc ở một số
cluster. `ready` của nguồn = AND `ready` của các đích được chọn.

**`router_psum`** (mode 3 bit):

| Mode | Đường đi |
|---|---|
| 0, 4 | GLB → PE, PE → GLB (chuỗi chỉ trong 1 cluster) |
| 1 | PE → xuống cluster dưới |
| 2 | trên → xuống (chuyển tiếp) |
| 3 | trên → PE (cluster cuối chuỗi nhận psum đầu vào) |
| 5 | GLB → xuống, PE → GLB (cluster đầu chuỗi) |
| 6 | GLB → xuống, trên → GLB |
| 7 | GLB → PE, trên → GLB |

Bit 2 của mode được `psum_pipeline`/`router_configurator` hiểu là "bắt đầu chuỗi".

**`router_wght`** (1 bit): 0 = lấy từ GLB, đưa vào PE và chuyển sang cluster bên cạnh;
1 = nhận từ cluster bên cạnh.

### 7.10 `delay_cluster`

Trễ cố định **22 tầng** trên đường psum PE → GLB (để kết quả đến đúng lúc
`psum_pipeline` ghi). Cổng `delay_psum_glb_i` bị bỏ qua (logic chọn độ trễ đã bị comment).

### 7.11 `PE_cluster`

- Mảng `PE_ROWS (= NUM_GLB_WGHT) × PE_COLUMNS (= NUM_GLB_PSUM)` PE, kiểu `PE_MODULE`
  (`pe_b` mặc định, `PE_simple` khi define `USE_PE_SIMPLE`).
- **iact**: mọi PE nhận đủ `NUM_GLB_IACT` luồng; PE chọn bằng `iact_choose`. Ở
  `gemm_mode` với `NUM_GLB_IACT ≥ PE_ROWS`, PE hàng `j` lấy luồng `j`.
  `pe_iact_ready[g]` = AND của mọi PE.
- **weight**: luồng `j` vào cả hàng PE `j`; `pe_wght_ready[j]` = AND các cột.
- **psum** (mỗi cột): hàng `PE_ROWS-1` nhận `mux2(psum_choose ? từ router : trực tiếp từ
  cluster dưới)`; hàng `j` đưa psum vào hàng `j-1`; hàng 0 xuất ra cả đường trực tiếp và
  router. `demux2` trả `ready` về đúng nguồn.
- Cổng `SYSTOLIC_GEMM_EN` (chuyển iact giữa PE) không dùng trong FPGA.

### 7.12 `pe_b` — PE mặc định

Ghép `mux_iact` + `pe_ctrl` + `pe_iact_unit` + `pe_wght_unit` + `pe_mac_unit`. Chỉ hỗ trợ
`SERIAL = 1`, `USE_DSP = 0` (kiểm tra lúc elaborate). `psum_ready_o = psum_ready_i &
psum_select`.

```
 iact (NUM_GLB_IACT luồng) ─► mux_iact ─► pe_iact_unit ─ token {value, col, last} ─┐
                                                                                 ▼
 weight ─────────────────────────────► pe_wght_unit ─ beat {iact, w[PM], addr[PM]} ─► pe_mac_unit ─► psum ra
                                            ▲                                       ▲
 data_stream (3 word cấu hình) ──► pe_ctrl ─┴─ start / run / rd_en / clear ─────────┘   psum vào
```

**`pe_ctrl`**:

- Giải mã `stream_data` (27 bit): `m0 = [5:0]`, `c0 = [12:9]`,
  `iact_addr_max = [18 +: ...]`, `x_line_rep = [25:22]`, `raw_wght = [26]`;
  `csc = WGHT_SPARSE & ~(RUNTIME & [8])`; `iact_sparse = IACT_SPARSE & ~(RUNTIME & [17])`.
- Layer chồng lượt (`PASS_OVERLAP ≠ 0` và `stream_data[7]`): `iact_ready` luôn bằng 1, empty
  pass không hạ `wght_ready`. `PASS_OVERLAP ≥ 2`: `wght_ready` cũng luôn bằng 1.
- `free_next_o`: chu kỳ sau PE rảnh (nếu không có lượt nào bắt đầu); `PE_cluster` gom 12 PE
  qua một thanh ghi thành `pes_idle_o`.
- Cờ `iact_set`/`wght_set` (SPad đã được nạp), `compute_pending`. Bắt đầu tính khi cả hai
  SPad có dữ liệu; nếu một SPad rỗng → **empty pass** (giữ 16 chu kỳ, không tính).
- FSM `S_IDLE → S_RUN → S_WAIT → S_SEND` (+ `S_EMPTY`). Dense-dense kết thúc khi đếm đủ
  `n_pass × wpc` beat; các chế độ khác kết thúc ở `last_beat`/`wght_done`. `run_o` chặn
  đến `s+4` (CSC) hoặc `s+1`. `rd_en = psum_enable & !RUN`; `clear_used` khi idle.
- Xuất mã trạng thái kiểu PE.v cũ cho debug: 0 IDLE, 1–5 LOADING, 6 CALC, 7 WAIT,
  8 SEND, 9 EMPTY.

**`pe_iact_unit`**:

- Phía ghi: `data_pipeline_iact` → SPad địa chỉ (chỉ khi sparse) và SPad dữ liệu
  (16 entry).
- Phía đọc: phát luồng **token** `{value, col, last}` qua FIFO 2 entry; `col` = tag (sparse)
  hoặc chỉ số (dense). Số token `N = addrSPad[addr_max-1]` (sparse) hoặc
  `c0 × addr_max` (dense). Token đầu ra ở `s+2` (sparse) / `s+1` (dense).
- `PASS_OVERLAP ≠ 0`: SPad dữ liệu có hai ngăn (`SPad_DP`, bit địa chỉ cao = ngăn); đầu mỗi
  lượt hai ngăn đổi vai, `N` sparse là số iact bộ ghi đã đếm (không dựng SPad địa chỉ).

**`pe_wght_unit`**:

- Phía ghi: `data_pipeline_wght` (chế độ raw khi FC hoặc layer dense trên phần cứng CSC).
- **CSC**: tầng F tra `start/end` của cột từ SPad địa chỉ (cột liên tiếp dùng `end` của
  cột trước làm `start`, nên không có bong bóng), tầng E đọc 1 word/chu kỳ. Cột rỗng
  không sinh beat.
- **Dense**: con trỏ `e_ptr` đếm liên tục; **JUMP** (weight dense + iact sparse): cột bắt
  đầu ở `col × wpc` (có thanh ghi).
- Mỗi beat gồm: giá trị iact, `PARALLEL_MACS` weight, `PARALLEL_MACS` địa chỉ psum
  (CSC: `base + overhead (+1 mỗi làn)`; dense: `k × PM + p`), `lane_en` (dense: `< m0`),
  `last_beat`, `done`, `read_last_word`.
- `PASS_OVERLAP ≥ 2`: cả hai SPad có hai ngăn (`SPad_DP`); đầu lượt chỉ đổi ngăn nếu có weight
  mới từ lần đổi trước, nên layer gửi weight một lần đọc mãi một ngăn.

**`pe_mac_unit`**:

- Mỗi làn: `multiplier` (có thanh ghi) → `adder` (có thanh ghi) → ghi `SPad_DP` psum ở
  `t+2`.
- **Forwarding** khi hai beat liên tiếp cộng vào cùng địa chỉ: khoảng cách 1 lấy thẳng
  đầu ra adder; khoảng cách 2 lấy `fwd2_data` (bỏ qua lần đọc va chạm); ≥ 3 đọc SPad.
- Bitmap `used` đánh dấu địa chỉ đã ghi (chưa ghi = 0), xoá khi idle.
- Đọc ra: `rd_en` đọc tuần tự địa chỉ `k`; làn 0 cộng `psum_in` (psum từ PE bên dưới);
  `adder_tree` cộng các làn. Độ trễ `L = 2 + TREE_STAGES` (= 3 khi PM ≤ 2);
  `psum_enable_o` trễ tương ứng.

### 7.13 `data_pipeline_iact` và `data_pipeline_wght`

- **iact**: tách word 24 bit thành slot 12 bit; bỏ 0 trừ khi dense
  (`!SPARSITY_EN | keep_zeros_i`); tag = `transmission_counter_delay`; SPad địa chỉ ghi
  `overhead+1` khi `transmission_counter >= data_storage_1 + first_spad_max`. Có đường
  riêng cho layer 1 kênh (bug #17).
- **weight**: pipeline 2 tầng; sửa `overhead_output` khi vượt biên filter; word bằng 0 bị
  bỏ trừ khi raw hoặc dense; `first_spad_words = addr + 2`.

### 7.14 `quantization_unit`, `activation_table`, `ring_buffer_pipelined`

- **`quantization_unit`**: 3 tầng như mục 6.6. `psum_pipeline` tạo `TRANS_WORDS` bản,
  nhưng chỉ `WRITEBACK_WORDS = min(TRANS_WORDS, NUM_GLB_PSUM)` làn (= 4 ở baseline) có
  đầu ra được dùng (và chỉ các làn này có `activation_table`); synthesis bỏ các làn còn
  lại. Mỗi làn dùng 1 DSP cho phép nhân `mant × sum`.
- **`activation_table`**: các bank LUTRAM (8 bank × 32 sâu = 256 entry), chỉ số =
  giá trị + 128 (đảo MSB).
- **`ring_buffer_pipelined`**: FIFO vòng trên `RAM_DP` (32 bit × 2^5), con trỏ đọc bắt đầu
  ở 2, con trỏ ghi ở 0, quay vòng tại `limit = psum_size_x - 1`. `limit` 0/1 dùng đường
  bypass thanh ghi (bug #27).

### 7.15 Bộ nhớ, số học, tiện ích

- `RAM_SP` → `RAM_SP_generic` (hoặc bản riêng nếu `OPENEYE_RAM_SPECIFIC`): 1 cổng, write
  mask, đọc 1 chu kỳ (+1 nếu Pipelined).
- `RAM_DP` → `RAM_DP_generic`: 1 cổng đọc + 1 cổng ghi; mô phỏng báo lỗi khi đọc/ghi cùng
  địa chỉ cùng chu kỳ.
- `SPad_SP`, `SPad_DP`: bọc RAM với Pipelined=0.
- `multiplier`, `adder`: có thanh ghi, xuất 0 khi không `enable`.
- `adder_tree`: log2(N) tầng `adder`, valid đi theo pipeline.
- `mux2`: `y = sel ? a : b`; `demux2`; `RST_SYNC`.

### 7.16 `PE_simple`

PE dense thay thế (GEMM, 1 MAC/chu kỳ), FSM `IDLE → LOADING_1 → CALCULATING →
WAIT_TO_SEND_PSUM → SEND_PSUM`. Chỉ dùng khi define `USE_PE_SIMPLE`.

---

## 8. Luồng dữ liệu

### 8.1 Toàn cảnh

```
            DMA vào 64 bit
                 │
   ┌─────────────┼────────────────────────────────────────────────────────────┐
   │ OpenEye_FPGA▼                                                             │
   │   ┌──────────────┐  cấu hình  ┌─────────────────────┐                     │
   │   │ dma_storage  │──────────► │ router_configurator │──► mode router      │
   │   └──────────────┘            └─────────────────────┘                     │
   │        │ (mọi khối đọc trường cấu hình)                                   │
   │        ▼                                                                  │
   │  iact ─► BUFFER_A ─CONVERT_IACT─► iact_stream_constructor[cluster] ──┐    │
   │                ▲                                                     │    │
   │                └──── ghi ngược (RECEIVE_PSUMS_TO_IACT) ◄──────┐      │    │
   │                └──── pooling (MAXPOOLING_*) ◄─ ring_buffer    │      │    │
   │  weight ─► wght_buffer (URAM) ─────────────────────────────┐  │      │    │
   │  bias ───► psum_pipeline ◄──► PSUM RAM                     │  │      │    │
   │  quant ──► quant_reg ─► quantization_unit ─► act_table ────┼──┘      │    │
   │                 │   ▲                                      ▼         ▼    │
   │                 │   │ psum kết quả          ┌──────────────────────────┐  │
   │                 │   └───────────────────────│     OpenEye_Parallel     │  │
   │                 └── psum đầu vào ─────────► │   (lưới cluster × PE)    │  │
   │                                             └──────────────────────────┘  │
   │  psum_pipeline (PSUM_SEND_RESULTS) ─────────────────────► DMA ra 64 bit   │
   └───────────────────────────────────────────────────────────────────────────┘
```

### 8.2 Đường iact

```
DMA ─(GET_IACT, thanh ghi dịch)─► BUFFER_A[0..IACT_RAM_CELLS-1]  (64 bit = 8 giá trị int8)
    ─(CONVERT_IACT: duyệt x/y, padding, stride)─► iact_input_window (16 bit = cặp kênh)
    ─► storage_i của mọi constructor (mỗi constructor lọc phần x của cluster mình, en_store)
    ─► RAM riêng của constructor (PAGU ghi 3 mức)
    ─(ENCODE, PAGU đọc 5 mức, lặp lại cho mỗi lượt weight / x_line_rep)─►
       NUM_GLB_IACT luồng 24 bit + iact_choose cho từng PE
    ─► OpenEye_Parallel ─► OpenEye_Cluster: router_iact (GLB → PE / lân cận)
    ─► GLB_cluster (đi thẳng) ─► PE_cluster: mọi PE thấy mọi luồng
    ─► pe_b.mux_iact (chọn theo iact_choose) ─► data_pipeline_iact
    ─► SPad iact địa chỉ + dữ liệu (bỏ 0 nếu sparse)
```

### 8.3 Đường weight

```
DMA ─(GET_WGHT)─► thanh ghi dịch ─► [layer dense trên phần cứng CSC: mở rộng 8→12 bit]
    ─► wght_buffer (URAM, 1 hàng = word cho mọi hàng PE của mọi cluster)
    ─(sau WAIT_CYCLE: đọc tuần tự, wght_enable theo hàng)─► OpenEye_Parallel
    ─► router_wght (lấy từ GLB hoặc từ cluster bên cạnh) ─► PE_cluster hàng j
    ─► mọi PE của hàng j ─► data_pipeline_wght ─► SPad weight địa chỉ + dữ liệu (CSC)
```

Weight được nạp một lần cho mỗi lượt tính và dùng cho mọi vị trí x của đoạn iact; iact
được phát lại (`x_line_rep`, PAGU đọc) cho từng lượt weight.

### 8.4 Đường psum (cộng dồn, nối chuỗi qua cluster)

Trong một cluster, psum đi **từ hàng PE dưới cùng lên hàng 0**. Khi một hàng output cần
nhiều hơn 3 hàng kernel (`needed_y_cls > 1`), chuỗi kéo dài qua nhiều hàng cluster:

```
 cluster cr=0 (đầu chuỗi, mode 5):  GLB ──► xuống ┐           PE hàng 0 ─► GLB ─► delay_cluster ─► PSUM RAM
                                                  │                ▲
 cluster cr=1 (giữa,   mode 2):     trên ─► xuống ┤           (trực tiếp từ cluster dưới)
                                                  │                ▲
 cluster cr=2 (cuối,   mode 3):     trên ─► PE hàng dưới cùng ─► … ─► PE hàng 0 ─┘
```

1. `psum_pipeline` (`CALCULATE_PSUM`) đọc bias / psum trước đó từ bộ đệm psum, đưa vào
   router psum của cluster đầu chuỗi.
2. Router chuyển xuống đến cluster cuối chuỗi; ở đó `psum_choose = 1` cho mux hàng dưới
   cùng lấy psum từ router.
3. psum đi lên qua mọi hàng PE, qua đường trực tiếp sang cluster phía trên (mux
   `psum_choose = 0`), tiếp tục lên.
4. Hàng PE 0 của cluster đầu chuỗi đưa kết quả vào router (PE → GLB) → `delay_cluster`
   (22 tầng) → `psum_pipeline` (`PSUM_GET_RESULTS`) ghi vào bộ đệm psum.

Với chuỗi chỉ trong một cluster: mode 0/4 (GLB → PE, PE → GLB).

### 8.5 Đường ra

- **Ra DMA** (`send_data_out = 1`): `PSUM_SEND_RESULTS` đọc bộ đệm psum, mỗi beat 64 bit
  chứa `PSUM_OUTPUT_WORDS` giá trị; `last_data_o` ở word cuối. FSM chính chờ ở
  `WAIT_FOR_RESULTS`.
- **Ghi ngược** (`send_data_out = 0`): `SEND_PSUM_TO_IACT` → `quantization_unit`
  (+ bảng activation) → top `RECEIVE_PSUMS_TO_IACT` chuyển vị → `BUFFER_A`. Layer sau
  gửi `skipIact = 1` để không phải nạp iact lại.

### 8.6 Đường pooling

`BUFFER_A` → `MAXPOOLING_READ` (so sánh byte, max hàng trên giữ ở `ring_buffer_pipelined`)
→ `pooling_regs` → `MAXPOOLING_SEND` → `BUFFER_A`. Không đi qua mảng PE.

---

## 9. Tiến trình một layer từ đầu đến cuối

Ví dụ một layer conv có kết quả ghi ngược trên chip:

1. **Cấu hình**: host gửi `TRANSMISSIONS` word thanh ghi (14 word ở baseline) + bitmap
   PE được tính (`GET_PARAMETERS`), rồi các word mode router (`GET_ROUTER_CONFIG`).
2. **Nạp dữ liệu**: iact (nếu không `skipIact`) → `BUFFER_A`; weight → `wght_buffer`;
   bias → `psum_pipeline` / bộ đệm psum; 20 word tham số lượng tử; 32 word bảng
   activation nếu `act_mode = 2` và chưa giữ bảng.
3. **Phân phối iact** (`START_CONVERTER`, `CONVERT_IACT`): top duyệt ảnh, mỗi
   constructor giữ phần của cluster mình.
4. **Cấu hình PE**: `OpenEye_Parallel` gửi 3 word `stream_data` đến mọi PE.
5. **Tính** (`WAIT_CYCLE` → tính): với mỗi lượt (`needed_cycles`):
   - weight của lượt được đọc từ `wght_buffer` và nạp vào SPad weight của các hàng PE;
   - constructor phát iact, PE nạp SPad iact;
   - `pe_ctrl` thấy cả hai SPad có dữ liệu → chạy pass: duyệt token iact × cột weight,
     nhân-cộng vào SPad psum;
   - `psum_pipeline` đưa psum đầu vào chuỗi, PE đọc SPad psum ra, cộng dồn qua các hàng;
   - kết quả về bộ đệm psum.
6. **Kết thúc layer**: hoặc gửi ra DMA (`WAIT_FOR_RESULTS`, `last_data_o`), hoặc lượng tử
   + ghi ngược (`RECEIVE_PSUMS_TO_IACT`). Sau đó FSM quay về `GET_PARAMETERS` chờ layer
   sau.

Layer pooling: `GET_PARAMETERS` (1) → `GET_ROUTER_CONFIG` (2) → `GET_QUANTIZE` (6) →
`MAXPOOLING_READ` (12) ⇄ `MAXPOOLING_SEND` (13), `MAXPOOLING_WAIT` (14) giữa các lượt →
`GET_PARAMETERS`. Không có iact, weight, bias; các word lượng tử vẫn được gửi (và bị đếm,
xem bug #58 ở mục 11).

Đo thời gian từng pha: biến môi trường `OPENEYE_PROFILE` (xem
`doc/perf/baseline_2026-11-18`). Kết quả đo cho thấy pha nạp và pha tính **không chồng
lên nhau** (FSM chạy tuần tự). Bản dựng `PASS_OVERLAP = 1` chồng việc gửi iact của lượt sau
lên lượt đang tính, `PASS_OVERLAP = 2` chồng cả weight và việc trả psum.

---

## 10. Synthesis và tài nguyên

### 10.1 Cách chạy

```bash
venv/bin/python tools/export_vivado.py --clock-ns 4 --name <tên> --out /mnt/c/openeye_vivado
```

```bash
cd /mnt/c && cmd.exe /c "cd /d C:\openeye_vivado\<tên> && C:\App_download_by_Fi\Xilinx\Vivado\2024.2\bin\vivado.bat -mode batch -source synth_ooc.tcl -tclargs xczu7ev-ffvc1156-2-e 4 impl"
```

- `export_vivado.py` sinh header + `dma_storage.v`, copy `hdl/*.v` (trừ `dma_storage.v`
  cũ), viết `filelist.f`, `constraints.xdc` (clock trên `clk_i`), `synth_ooc.tcl`.
  Tuỳ chọn `--set THAM_SO=GIA_TRI`, `--define TÊN`, `--part`.
- Synthesis **out-of-context** (không có pin I/O): số liệu là của riêng lõi.
- Report ở `C:\openeye_vivado\<tên>\reports\` (`utilization*.txt`,
  `timing_summary_route.txt`…). Kết quả lưu lại trong `doc/synth/`.
- Một lần chạy synth + place & route mất khoảng 15–40 phút; nên chạy một mình.

### 10.2 Tài nguyên (cấu hình baseline, ZU7EV, 4 ns)

Theo `doc/synth/2026-12-12_route4ns_head_zu7ev` (chạy lại ngày 2026-12-12 trên RTL
hiện tại; trùng khớp từng con số với `doc/synth/2026-12-07_route4ns_bug27_zu7ev`):

| | Sau route |
|---|---|
| LUT | 59 217 (25,7 % của ZU7EV) |
| FF | 41 594 (9,0 %) |
| Block RAM tile | 188 (60,3 %) |
| URAM | 12 (12,5 %) |
| DSP | 4 (0,2 %) |
| WNS / WHS @ 4 ns | +0,152 ns / +0,009 ns (đạt 250 MHz, fmax ≈ 260 MHz) |

Phân bổ theo khối (report phân cấp sau synthesis của cùng lần chạy; tổng LUT sau
synthesis 60 859, sau route 59 217):

| Khối | LUT | FF | BRAM36 | BRAM18 | URAM |
|---|---|---|---|---|---|
| `OpenEye_Parallel` (48 PE + router + delay) | 48 488 | 34 936 | 0 | 48 | 0 |
| — mỗi `pe_b` | TB 997 (958–2 273) | ~702 | 0 | 1 (SPad) | 0 |
| `psum_pipeline` | 4 050 | 1 722 | 0 | 0 | 0 |
| `router_configurator` | 2 261 | 133 | 0 | 0 | 0 |
| `dma_storage` | 2 168 | 810 | 0 | 0 | 0 |
| 4 × `iact_stream_constructor` | ~600 mỗi cái | ~330 | 5 mỗi cái | 0 | 0 |
| 8 × bộ đệm psum (`PSUM_RAM_*`) | 36 mỗi cái | 37 | 18 mỗi cái | 0 | 0 |
| 4 × `BUFFER_A` | 32–98 | 0 | 0 | 0 | 1 mỗi cái |
| `wght_buffer` | 452 | 288 | 0 | 0 | 8 |

- Khoảng 80 % LUT nằm trong 48 PE. Bộ nhân trong PE dùng LUT (`USE_DSP = 0`); 4 DSP
  là 4 `quantization_unit` đang được dùng.
- BRAM: 144 BRAM36 cho bộ đệm psum + 20 cho RAM của constructor + 48 BRAM18 (= 24
  BRAM36) cho SPad của PE = 188.
- URAM: 8 cho `wght_buffer` + 4 cho `BUFFER_A` = 12.

**Đường critical (sau route, slack +0,152 ns)**: từ `pe_ctrl.stream_data_reg[20]` của
một PE trong cluster (1,1) đến `pe_iact_unit.n_q_reg[2]` của một PE trong cluster (0,0);
chỉ 2 tầng logic (LUT4 → LUT6) nhưng 91,5 % là trễ dây. Mọi PE nhận cùng 3 word cấu hình
nên Vivado gộp 48 bản `stream_data` thành một, và một LUT4 (fan-out 48) tính phần chung
của `n_q` (số token iact) rồi kéo dây đến cả 48 PE trên khắp chip (2,6 ns dây). Đây cũng
là lý do một PE có 2 273 LUT: nó gánh phần logic dùng chung đó. Nếu cần tăng tần số,
chỗ đầu tiên nên xem là logic giải mã cấu hình này (ví dụ thêm một tầng thanh ghi
sau `stream_data`, hoặc không cho Vivado gộp các thanh ghi trùng nhau).

---

## 11. Những điểm dễ nhầm / hạn chế đã biết

- **`hdl/dma_storage.v` đã cũ**: không sửa file này để đổi cấu hình; sửa
  `test/cocotb_fpga/regmap.yaml`.
- **Hai thứ tự chỉ số** (iact column-major, psum row-major) — mục 5.4.
- **Chỉ số tham số lượng tử luôn 0** (`current_filter`), mọi kênh dùng bộ tham số 0.
- **Mode router không xoay trong lúc tính** (nhánh xoay chỉ chạy ở mã trạng thái 12).
- **`delay_cluster`** luôn 22 tầng, bỏ qua cổng chọn độ trễ.
- **`GLB_cluster`** không có RAM khi `SERIAL = 1`; `SERIAL = 0` chưa được kiểm chứng.
- **FSM tuần tự**: nạp weight/iact và tính không chồng lên nhau (trừ bản dựng
  `PASS_OVERLAP ≥ 1`, mục 7.6).
- **Ràng buộc phía phần mềm** (bị chặn trong Python, không phải lỗi RTL đang mở):
  pooling chiều rộng lẻ (#57) và > 64; số kênh lớp giữa/Dense nên là bội của 4 (#45);
  lượt weight không đều (#40). Danh sách đầy đủ: `README_FI.md` và `doc/experiments/`.
- **Bug #58 đang mở**: với layer pooling, `GET_QUANTIZE` hạ `ready_dma_o` nhưng vẫn đếm
  các chu kỳ có `enable_dma_i` như thể đã nhận word lượng tử. Driver mặc định trong test
  không bị ảnh hưởng; driver tôn trọng `ready` thật (`OPENEYE_MEM`, board) bị treo/sai
  (`doc/experiments/2026-12-11_pooling_quant_ready.md`).
- **File không dùng** (mục 3): `af_cluster`, `dsp_unit`, `varlenFIFO`, `data_pipeline`,
  `RAM_DP_RW*`, `SPad_DP_RW`. Không xoá được ngay vì một số test cũ còn tham chiếu.
- **Lint**: `tools/lint_check.py` so sánh với `tools/lint_baseline` (Verilator); mọi sửa
  RTL cần chạy lại lint và regression.
