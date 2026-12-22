# FSM đầu-cuối và sự chồng lấn của các phase, 2026-12-10

Câu hỏi của bạn: các phase trong máy trạng thái chạy song song hay chồng lấn; giữa các phase là song song hay chồng lấn;
trong một phase thì các hành động chạy song song hay chồng lấn; nếu chồng lấn thì đo thế nào. **Chỉ quan sát: không đổi
RTL, không đổi logic testbench.** Thư mục kèm theo: `doc/experiments/2026-12-10_fsm_overlap/`.

## 1. Các máy trạng thái (đọc từ RTL, kiểm bằng trình tự đo được)

| Khối | Tệp | Vai trò |
|---|---|---|
| FSM chính (Process 6) | `hdl/OpenEye_FPGA.v` | 16 trạng thái, một vòng mỗi layer: 1 `GET_PARAMETERS` → 2 `GET_ROUTER_CONFIG` → 3 `GET_IACT` (bỏ qua khi input đã trên chip) → 4 `GET_WGHT` → 5 `GET_BIAS` → 6 `GET_QUANTIZE` (→ 15 `GET_ACTIVATION` với hàm kích hoạt dạng bảng) → 7 `START_CONVERTER` → 8 `CONVERT_IACT` → 9 `WAIT_CYCLE` → 11 `RECEIVE_PSUMS_TO_IACT` (layer giữa) hoặc 10 `WAIT_FOR_RESULTS` (layer cuối) → 1. MaxPool: 1 → 2 → 6 → 12 `MAXPOOLING_READ` ⇄ 13 `MAXPOOLING_SEND` (14 `MAXPOOLING_WAIT`) → 1 |
| FSM psum (Process 8) | `hdl/psum_pipeline.v` | Trong 10 / 11: 0 `PSUM_IDLE` → [1 `WAIT_TO_SEND_READY_SIGNAL` → 2 `CALCULATE_PSUM` → 3 `PSUM_GET_RESULTS`] mỗi lượt → 4 `WAIT_FOR_SENDING_RESULTS` → 5 `PSUM_SEND_RESULTS` (ra host) hoặc 6 `SEND_PSUM_TO_IACT` (lượng tử, ghi ngược) → 0 |
| Luồng dữ liệu (Process 5) | `hdl/OpenEye_FPGA.v` | Mỗi lượt: bộ đệm weight → PE (`wght_buffer_en_r`), bộ chuyển iact → PE (`iact_enable_i_oep_w`), xong thì xung `compute_reg` |
| Các tiến trình khác | `hdl/OpenEye_FPGA.v` | Process 2 đếm lượt, 3 tham số bộ chuyển, 4 cho phép ghi bộ chuyển, 7 router |
| FSM của PE | `hdl/pe_ctrl.v` (48 PE) | 0 IDLE → 1–5 LOADING → 6 CALCULATING → 7 WAIT → 8 SEND → 0; 9 EMPTY |

Trình tự đo được ở L11 (chạy riêng, input đã trên chip nên không có 3): 1 (15) → 2 (3) → 4 (7.680) → 5 (32) → 6 (40) →
7 (4) → 8 (1.154) → 9 (65) → 11 [FSM psum 0 (100), rồi 64 lượt × (1: 64, 2: 20–60, 3: 33), 4, 6, 0] → 1.

## 2. Cách đo

Profiler (`rtl_test_utils.profile_dma_phases`) gán mỗi chu kỳ vào đúng một phase theo trạng thái FSM, nên không thấy
chồng lấn. Bộ đo mới `probe_overlap.py` (module cocotb bọc `OpenEye_FPGA_tb`, chạy qua `run_probe.py`, Icarus) đọc ở mỗi
chu kỳ 11 cờ bận:

| Cờ | Tín hiệu |
|---|---|
| DMA vào / ra | `enable_dma_i_reg & ready_dma_o` / `enable_dma_o & ready_dma_i` |
| bộ chuyển iact | FSM chính ở 8 |
| gửi iact → PE | `iact_enable_i_oep_w != 0` |
| gửi weight → PE | `wght_buffer_en_r` |
| PE nạp lượt | `current_state_computing` 1–5 của PE (0,0) mỗi cluster |
| PE nhân (MAC) | `beat_valid` của bất kỳ PE nào trong 48 (một beat vào `pe_mac_unit`) |
| đọc psum từ PE | `psum_enable_o != 0` |
| lượng tử | FSM psum ở 6 |
| ghi bộ đệm iact | bất kỳ `iact_buffer_en_w[a]` |
| pooling | FSM chính ở 12–14 |

Đếm số chu kỳ theo (phase, mặt nạ cờ) cho từng layer, và theo từng lượt của phase tính; ba lượt đầu của mỗi layer giữ
từng chu kỳ (biểu đồ Gantt). `analyse_overlap.py` suy ra: chu kỳ bận B_i của mỗi khối, chu kỳ chung C_ij của mỗi cặp,
phân bố số khối bận cùng lúc, và chỉ số chồng lấn **O = ΣB_i − U** (U = số chu kỳ có ít nhất một khối bận; O = 0 khi các
khối thay phiên, O > 0 khi có chồng lấn).

Ghi chú khi viết bộ đo: tín hiệu `run` của `pe_b` không phải "đang nhân" (`run_o = ~(S_RUN & cnt < 4)`: không bị chặn),
nên lần thử đầu báo MAC ở mọi chu kỳ; cờ MAC dùng `beat_valid`. Lần đo đầu của 6 layer lấy các cờ ghi bộ đệm iact bằng `range(32)`, nhưng nền tảng này có 4 bank (`IACT_RAM_CELLS`), nên `IndexError` làm danh sách rỗng và cờ "ghi bộ đệm iact" luôn 0; bộ đo nay lấy phần tử tới khi hết và dừng hẳn nếu không lấy được, cả 6 layer đã đo lại. Đọc tín hiệu qua cocotb làm Icarus chậm khoảng 10 lần
(và máy đang bận huấn luyện), nên đo 6 layer đại diện, mỗi layer chạy riêng (`OPENEYE_LAYER_ONLY`): L0 (Conv 32 × 32, có
`GET_IACT`), L2 (MaxPool), L3 (Conv 16 × 16), L7 (Conv 8 × 8), L11 (Conv 4 × 4), L16 (Dense, kết quả ra host). Đọc thô
(`_handle.get_signal_val_binstr`) thay vì `.value` cho kết quả giống hệt (L11: cùng mặt nạ, cùng trình tự trạng thái,
cùng các lượt), không nhanh hơn rõ.

Chạy lại (từ thư mục gốc):

```bash
bash doc/experiments/2026-12-10_fsm_overlap/probe_layers.sh 16 2 7 0 3 11
venv/bin/python doc/experiments/2026-12-10_fsm_overlap/analyse_overlap.py doc/experiments/2026-12-10_fsm_overlap/overlap_summary.json 0=doc/experiments/2026-12-10_fsm_overlap/runs/L0.json 2=doc/experiments/2026-12-10_fsm_overlap/runs/L2.json 3=doc/experiments/2026-12-10_fsm_overlap/runs/L3.json 7=doc/experiments/2026-12-10_fsm_overlap/runs/L7.json 11=doc/experiments/2026-12-10_fsm_overlap/runs/L11.json 16=doc/experiments/2026-12-10_fsm_overlap/runs/L16.json
```

## 3. Kết quả (6 layer, ảnh 0, chế độ (1,1); `overlap_report.txt`, `overlap_summary.json`)

Cả 6 lần chạy PASS (bộ đo chỉ quan sát; các phép kiểm của testbench vẫn chạy). Chu kỳ theo trạng thái FSM chính:

| Layer | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 11 / 10 | MaxPool 12 / 13 / 14 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| L0 Conv 32 × 32 × 4 → 32 | 15 | 3 | 512 | 960 | 16 | 40 | 4 | 2.314 | 65 | 31.238 | |
| L2 MaxPool 32 × 32 × 32 | 15 | 3 | | | | 40 | | | | | 4.227 / 2.048 / 381 |
| L3 Conv 16 × 16 × 32 → 64 | 15 | 3 | | 15.360 | 32 | 40 | 4 | 5.186 | 65 | 104.802 | |
| L7 Conv 8 × 8 × 64 → 64 | 15 | 3 | | 15.360 | 32 | 40 | 4 | 3.202 | 65 | 42.054 | |
| L11 Conv 4 × 4 × 64 → 64 | 15 | 3 | | 7.680 | 32 | 40 | 4 | 1.154 | 65 | 9.738 | |
| L16 Dense 1024 → 10 | 15 | 3 | | 2.700 | 12 | 40 | 4 | 542 | 65 | 1.390 (10) | |

Bên trong 11 / 10, FSM psum: L0: 0 101, [1 8.145, 2 10.561, 3 4.224] qua 128 lượt, 4 3, 6 (ghi ngược) 8.204;
L3: [1 32.721, 2 50.973, 3 16.896] qua 512 lượt, 6 4.108; L7: [16.337, 16.129, 8.448] / 256 lượt, 6 1.036; L11:
[4.061, 3.193, 2.112] / 64 lượt, 6 268; L16: [255, 433, 630] / 15 lượt, 5 (ra host) 13. **Ghi ngược (6) chỉ chạy một
lần, sau lượt cuối**: kết quả của mọi lượt nằm trong bộ đệm psum tới cuối layer.

Cờ bận theo phase (6 layer cộng lại; % số chu kỳ của phase):

| Phase (chu kỳ) | Khối bận | Chồng lấn O |
|---|---|---:|
| nạp cấu hình (108), nạp weight (42.060), nạp bias (124), nạp lượng tử (240) | chỉ DMA vào (83–100 %) | 0 |
| nạp iact (512) | DMA vào 100 %, ghi bộ đệm iact 25 % (một hàng 4 bank sau mỗi 4 word) | 127 (25 %) |
| chuyển iact (12.743) | bộ chuyển 97 % | 0 |
| **tính (175.176)** | gửi weight 54 %, gửi iact 40 %, PE nhân 40 %, đọc psum 9 %, PE nạp 3 % | **84.659 (48 %)** |
| ghi ngược (14.032) | lượng tử 97 %, ghi bộ đệm iact 12 % | 1.980 (14 %) |
| pooling (6.656) | pooling 100 %, ghi bộ đệm iact 4 % | 255 (4 %) |
| đọc kết quả (14) | DMA ra 86 % | 0 |

Trong phase tính, cặp cùng bận: gửi iact + gửi weight 69.363 chu kỳ, đọc psum + gửi weight 15.296, đọc psum + gửi
iact 15.296; **PE nhân + gửi weight: 0, PE nhân + gửi iact: 0** (ở cả 6 layer). Số khối bận cùng lúc: 0: 6.525, 1:
99.288, 2: 54.067, 3: 15.296.

Lượt tính (trung bình; một lượt = từ một sườn lên của `wght_buffer_en_r` tới sườn sau):

| Layer | Lượt | Chu kỳ / lượt | Gửi weight | Gửi iact | MAC | Đọc psum | MAC / phase tính |
|---|---:|---:|---:|---:|---:|---:|---:|
| L0 | 128 | 244 | 98 | 72 | 70 | 16 | 39,4 % |
| L3 | 512 | 205 | 98 | 72 | 88 | 16 | 44,6 % |
| L7 | 256 | 164 | 98 | 72 | 51 | 16 | 31,9 % |
| L11 | 64 | 152 | 98 | 72 | 38 | 16 | 25,9 % |
| L16 | 15 | 93 | 38 | 36 | 26 | 6 | 28,6 % |

(Ghi chú 2026-12-22: lượt cuối của mỗi layer kéo tới hết pha writeback, khoảng 4.300 chu kỳ ở L3. Vì vậy cột "Chu kỳ /
lượt" là trung bình gồm cả phần đó, cao hơn lượt thật: L3 thật 196,5 chu kỳ (trung bình 511 lượt đầu, khớp compute / 512
của profile) so với 205 ở đây. Các cột gửi weight / gửi iact / MAC / đọc psum không bị ảnh hưởng đáng kể. Xem
`2026-12-21_nm0_p1.md` mục 8.3.)

## 4. Trả lời

- **Giữa các phase: nối tiếp.** FSM chính là một thanh ghi trạng thái; mỗi chu kỳ đúng một trạng thái. Nạp qua DMA
  (cấu hình → router → iact → weight → bias → lượng tử) theo đúng thứ tự stream, rồi chuyển iact, rồi tính, rồi ghi
  ngược (một lần ở cuối layer). DMA không nhận word nào ngoài các phase nạp và không có khối tính nào bận trong các
  phase nạp (chồng lấn 0). Layer sau chỉ bắt đầu khi layer trước xong (host gửi stream mới sau ready): không nạp trước
  weight của layer sau.
- **Trong một phase:**
  - nạp: một việc (DMA ghi bộ đệm), nối tiếp từng word; riêng nạp iact, việc ghi một hàng bộ đệm chồng lên word DMA
    kế tiếp (pipeline 1 tầng);
  - chuyển iact: 4 bộ chuyển (một mỗi cluster) song song với nhau;
  - tính: mỗi lượt, gửi weight (98 chu kỳ, cố định ở mọi Conv) và gửi iact (72) **song song**; đọc psum của lượt
    trước (16) **chồng lấn** với phần gửi của lượt sau; **PE nhân không bao giờ chạy cùng lúc với phần gửi**: nạp →
    nhân nối tiếp, nên PE chỉ nhân 26–45 % thời gian của phase tính. 48 PE nhân song song với nhau;
  - ghi ngược: lượng tử và ghi bộ đệm iact chồng kiểu pipeline (12 % chu kỳ);
  - pooling: đọc / so max / ghi trong pipeline của FSM chính.
- **Đo thế nào:** cờ bận của từng khối ở mỗi chu kỳ (bộ đo này), chu kỳ chung từng cặp, O = ΣB_i − U, dòng thời gian
  từng lượt; what-if (làm một việc nhanh hơn, xem tổng giảm bao nhiêu) để biết chồng lấn có giấu được thời gian không;
  trên FPGA: bộ đếm hiệu năng trong RTL (cần duyệt) hoặc ILA. Profiler theo phase không thấy được chồng lấn (mỗi chu kỳ
  một phase).
- **Hệ quả:** phần nạp mỗi lượt (≥ 98 chu kỳ) dài hơn phần nhân ở mọi layer đo (26–88); nếu nạp lượt sau chồng được lên
  lúc nhân (SPad đôi, S4), mỗi lượt còn khoảng max(nạp, nhân). Nạp weight qua DMA của layer sau có thể chồng lên phần
  tính của layer này nếu có bộ đệm weight thứ hai. Cả hai cần sửa RTL (cần bạn duyệt).

Ghi chú: profiler gán khoảng 100 chu kỳ đầu của trạng thái 11 (FSM psum còn ở 0) vào phase "ghi ngược", nhưng đó là gửi
weight / iact cho lượt đầu (bộ đo thấy 98 + 72 chu kỳ gửi trong "ghi ngược" của mỗi layer Conv).
