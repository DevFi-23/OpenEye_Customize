# P-B: thiết kế giao tiếp các khối của PE tách theo toán hạng (2026-11-30)

Đây là thiết kế: **chưa sửa RTL hay Python**, mọi bước cần bạn đồng ý.

Tài liệu ghép hai nguồn:
- phương án P-B của `2026-11-30_split_sparsity_en.md`;
- đề xuất FSM của bạn (bộ điều khiển activation sparse + bộ điều khiển weight dense đánh địa chỉ theo index, `mac_fire = iact_valid && wght_valid && mac_ready`), kèm 8 điểm đã thống nhất.

Mọi tham chiếu dòng là `hdl/PE.v` của dev `56d6de1`.

## 0. Nguyên tắc

1. **Cổng ngoài của PE giữ nguyên** (`PE_cluster.v` không đổi). PE mới là module `pe_b`, chọn bằng define `USE_PE_B` qua macro `PE_MODULE` sẵn có (`PE_cluster.v` dòng 13–17, đang dùng cho `PE_simple`). PE cũ là chuẩn so sánh cho tới khi qua điểm kiểm.
2. **Tham số:**
   - `IACT_SPARSITY_EN`, `WGHT_SPARSITY_EN`, mặc định bằng `SPARSITY_EN`.
   - Tổ hợp hợp lệ: (1,1) sparse như hôm nay, (0,0) dense như hôm nay, (1,0) mục tiêu.
   - (0,1) bị chặn bằng `$error` trong generate (khối weight hỗ trợ được, nhưng không có ích).
3. **SPad giữ nguyên ở S2 / S3:** số lượng, độ sâu, độ rộng, 1 cổng, đọc đồng bộ trễ 1 chu kỳ (`RAM_SP_generic`, `Pipelined(0)`). Riêng ở (1,0), SPad weight 8 bit mỗi weight và không có SPad địa chỉ weight.
4. **Thông lượng:** khối MAC nhận 1 beat (PM weight) mỗi chu kỳ. Giữa hai activation liên tiếp không có chu kỳ trống ở chế độ weight dense; ở chế độ CSC thì như hôm nay hoặc tốt hơn.
5. **Kết quả khớp từng bit** với PE cũ ở (1,1) / (0,0), và với lần chạy bước 2 ngày 18/11 (PE sparse đọc weight layout dense) ở (1,0). Số chu kỳ không được lớn hơn.

## 1. Các khối

```
                 data_stream_i / enable_stream_i      compute_i      psum_enable_i / psum_ready_i
                              │                           │                     │
                 ┌────────────▼───────────────────────────▼─────────────────────▼──────────┐
                 │ pe_ctrl: giải mã cấu hình (stream_data), FSM theo lượt, handshake ngoài   │
                 └──┬──────────────┬───────────────────────────┬────────────────┬──────────┘
          cfg / pass_start / load_clear                         │ rd_* (đọc ra)   │ iact_ready_o / wght_ready_o
                    │              │                            │                │
 iact_data_i ──►┌───▼──────────┐  tok_*   ┌──────────────┐  beat_*  ┌────────────▼──┐ psum_data_o
 iact_enable_i  │ pe_iact_unit ├─────────►│ pe_wght_unit ├─────────►│  pe_mac_unit  ├──────────►
                │ ghi + đọc    │ (FIFO 2) │ ghi + đọc cột│          │ nhân, cộng,   │ psum_data_i
                │ iact SPad    │          │ weight SPad  │◄─wght_data_i  psum SPad, │◄──────────
                └──────────────┘          └──────────────┘          │ chuyển tiếp   │
                                                                     └───────────────┘
```

| Module | Thay cho | Chứa |
|---|---|---|
| `pe_ctrl.v` | khung FSM chung của `gen_sparse_fsm` / `gen_dense_fsm` (IDLE, WAIT_TO_SEND_PSUM, SEND_PSUM, EMPTY_PASS), giải mã `stream_data` (dòng 925–970), cờ `iact_set` / `wght_set`, `compute_pending` | FSM theo lượt (mục 3) |
| `pe_iact_unit.v` | `data_pipeline_iact` + 2 SPad iact + phần duyệt iact của FSM sparse (LOADING_1–2, `next_iact`, `iact_addr_count`) và FSM dense (`iact_channel`) | Bộ ghi (như cũ), bộ duyệt CSC / dense → luồng token |
| `pe_wght_unit.v` | `data_pipeline_wght` + 2 SPad weight + phần tìm cột của FSM sparse (`wght_addr_vec`, `wght_data_start/end(_pre)`, LOADING_2–5) và `wght_filter` / `wght_data_vec` của FSM dense | Bộ ghi (CSC hoặc dense), bộ đọc cột → luồng beat, địa chỉ psum, mặt nạ làn |
| `pe_mac_unit.v` | multiplier / adder / DSP (dòng 2395–2470), `adder_tree`, psum SPad, `reuse_*`, `used_psum_memory`, `psum_spad_addr_w/delay` | Pipeline MAC cố định, chuyển tiếp, đọc ra psum |

Tổng mã dự kiến khoảng 1.500 dòng, thay cho 2.497 dòng của `PE.v`. Bỏ được khoảng 1.170 dòng của hai FSM trùng nhau.

## 2. Cấu hình (`pe_ctrl` → các khối, ổn định trong một layer)

| Tín hiệu | Rộng | Nguồn hôm nay | Dùng ở |
|---|---|---|---|
| `cfg_m0` | `FILTERS_M0_BITS` | `filters_reg_M0` (`stream_data[5:0]`) | wght (độ dài cột, mặt nạ làn), mac (không) |
| `cfg_c0` | 4 | `channel_reg_C0` | iact dense (số mục = C0 × `cfg_iact_addr_max`) |
| `cfg_iact_addr_max` | `IACT_ADDR_DATA` | `iact_addr_max_reg` | iact (ô SPad địa chỉ chứa tổng số mục) |
| `cfg_x_line_rep` | 4 | `iact_x_line_repetitions` | `data_pipeline_iact` (như cũ) |
| `cfg_raw_wght` | 1 | `raw_wght_w` (`stream_data[26]`) | wght CSC (FC / GEMM) |
| `cfg_wpc` | `WGHT_DATA_ADDR_BITWIDTH` | mới: ⌈M0 / PM⌉, có thanh ghi, tính khi cấu hình | wght dense |

## 3. `pe_ctrl`: FSM theo lượt

Các trạng thái và điều kiện giữ đúng như hôm nay (#31, `compute_pending`). Phần tính được giao cho các khối.

| Trạng thái | Vào khi | Ra khi | Đầu ra |
|---|---|---|---|
| IDLE | reset, SEND_PSUM kết thúc | `data_set & compute_pe & iact_nonempty & wght_nonempty` → RUN (phát `pass_start`); `data_set & compute_pe` (thiếu dữ liệu) → EMPTY; `psum_enable_i` → SEND | `iact_ready_o = wght_ready_o = 1`, `psum_select = 1` |
| RUN | | `beats_done` (beat cuối đã phát) → WAIT_SEND | ready = 0, `psum_select = 0` |
| WAIT_SEND (= WAIT_TO_SEND_PSUM) | | `psum_enable_i` → SEND | `iact_ready_o = wght_ready_o = 1` ngay khi vào (như hôm nay, để top nạp lượt sau trong lúc chờ đọc ra). Pipeline MAC xả 2 beat cuối trong trạng thái này, như hôm nay (không có trạng thái DRAIN riêng, mục 11.5) |
| SEND (= SEND_PSUM) | | `!psum_enable_i` → IDLE | điều khiển `rd_*` của khối MAC |
| EMPTY (= EMPTY_PASS) | | `psum_enable_i` → SEND | ready = 0 trong `EMPTY_PASS_HOLD` (16) chu kỳ, như hôm nay |

| Tín hiệu điều khiển | Hướng | Ý nghĩa |
|---|---|---|
| `pass_start` | ctrl → iact, wght, mac | Xung 1 chu kỳ: bắt đầu đọc một lượt; iact / wght về con trỏ đọc 0, mac xoá bitmap `used` |
| `load_clear` | ctrl → iact, wght | = `compute_pe` (xung đã giữ), cùng chức năng `compute_i` của hai data pipeline hôm nay (xoá phía ghi cho lượt sau) |
| `iact_loaded`, `wght_loaded` | iact / wght → ctrl | = `iact_set` / `wght_set` hôm nay (dữ liệu của lượt đã tới) |
| `iact_nonempty`, `wght_nonempty` | iact / wght → ctrl | `second_spad_words_* != 0` |
| `beats_done` | wght → ctrl | Beat có `beat_last` đã được MAC nhận |
| `mac_idle` | mac → ctrl | Không còn beat nào trong pipeline MAC. Chỉ dùng cho assertion mô phỏng: `psum_enable_i` không được tới khi `mac_idle` = 0 (đo được: lần ghi cuối ở +1, đọc ra sớm nhất ở +5, mục 11.5) |
| `rd_start`, `rd_active` | ctrl → mac | Vào SEND / đang SEND (đọc ra psum, mục 6.3) |

## 4. `pe_iact_unit` → `pe_wght_unit`: luồng token

| Tín hiệu | Rộng | Ý nghĩa |
|---|---|---|
| `tok_valid` | 1 | Có một activation cần nhân |
| `tok_ready` | 1 | Khối weight nhận token ở chu kỳ này |
| `tok_value` | `DATA_IACT_BITWIDTH` (8) | Giá trị activation |
| `tok_col` | `DATA_IACT_OVERHEAD` (4) | `column_idx`: chỉ số cột weight của activation, từ 0. **Bằng đúng `raw_tag`** (trường overhead 4 bit đọc từ IACT DATA SPad = vị trí 0-based của activation trong lượt, tính cả số 0), không cần chuẩn hoá (đo được, mục 11.1). Không phải `iact_data_spad_oh − 1`: số `− 1` ở dòng 854 / 1102 là địa chỉ đọc **con trỏ đầu** trong SPad địa chỉ weight. Dense: bộ đếm vị trí |
| `tok_last` | 1 | Token cuối của lượt |

**Quy tắc:**
- Bắt tay valid / ready kiểu AXI-stream: token chuyển khi `tok_valid & tok_ready`. Đầu ra lấy từ thanh ghi.
- Trong một lượt, `tok_col` tăng thật sự (thứ tự CSC); có assertion mô phỏng kiểm điều này.
- Chế độ CSC: không phát token cho mục bằng 0, vì các mục đó không có trong SPad.
- Chế độ dense: phát mọi mục, kể cả giá trị 0. Tuỳ chọn bỏ qua giá trị 0 lúc đọc nằm ở mục 8.

**Bộ đọc CSC** (thay LOADING_1–2):
- Khi có `pass_start`: đọc ô `cfg_iact_addr_max − 1` của IACT ADDR SPad để lấy N, tổng số mục của lượt (như dòng 1232 hôm nay).
- Sau đó đọc IACT DATA SPad ở địa chỉ 0 … N − 1, mỗi chu kỳ một ô, khi FIFO còn chỗ.
- Trễ khởi động: 2 chu kỳ (đọc SPad địa chỉ, rồi SPad dữ liệu) đến token đầu, so với 5 chu kỳ LOADING hôm nay.

**FIFO token:** sâu 2, quyết định phát lệnh đọc SPad theo **số ô đã dùng có thanh ghi** (ô trong FIFO + lệnh đọc đang bay < 2), nên không có đường tổ hợp từ `tok_ready` ngược về địa chỉ SPad iact.
- Mô hình chu kỳ (`2026-11-30_pe_b_checks/fifo_model.py`, mục 11.4) cho 0 chu kỳ trống với mọi N = 0 … 16, `cfg_wpc` = 1 … 8.
- Khi có áp lực ngược (backpressure) ngẫu nhiên không mất, không lặp token.
- Sâu 1 thì cần đường tổ hợp, nếu không sẽ trống 15 / 16 token.
- Ô thứ hai cũng là "token nhìn trước" cho chế độ CSC của khối weight (mục 5.2).

**Bộ đọc dense:** N = `cfg_c0 × cfg_iact_addr_max` (như dòng 1993), `tok_col` = địa chỉ đọc.

## 5. `pe_wght_unit` → `pe_mac_unit`: luồng beat

| Tín hiệu | Rộng | Ý nghĩa |
|---|---|---|
| `beat_valid` | 1 | Beat hợp lệ ở chu kỳ này (= `values_valid` hôm nay, cũng là `multiplier_en_i`) |
| `beat_ready` | 1 | Khối MAC nhận. Ở S2 / S3 luôn bằng 1 (pipeline MAC không bao giờ dừng, mục 6); giữ lại cho đệm đôi sau này |
| `beat_iact` | 8 | Giá trị activation của token đang xử lý (thay đường trễ `iact_data_current_1..3`) |
| `beat_wght[p]` | 8 × PM | Weight của làn p, lấy thẳng từ đầu ra SPad weight |
| `beat_lane_en[p]` | PM | Làn p có tích thật. 0 với ô đệm khi M0 lẻ, và với ô đệm / FILLER ở CSC: không ghi psum, không bật bitmap `used` |
| `beat_psum_addr[p]` | `PSUM_ADDR_BITWIDTH` × PM | Địa chỉ psum (chỉ số filter) của làn p |
| `beat_last` | 1 | Beat cuối của lượt |

Thời gian:
- Khối weight phát địa chỉ SPad ở chu kỳ t − 1 và đưa beat ra ở chu kỳ t, cùng lúc dữ liệu SPad có ở đầu ra.
- `beat_iact`, `beat_psum_addr`, `beat_lane_en`, `beat_last` là thanh ghi đi kèm địa chỉ.

### 5.1 Chế độ dense (`WGHT_SPARSITY_EN = 0`)

- Khi nhận token ở chu kỳ a: `weight_base_addr = tok_col × cfg_wpc`. Phép nhân 4 bit × ≤ 8 bit có thanh ghi, nằm ở tầng nhận token, nên không vào đường găng.
  - Đo được: các cột đầy đủ của layer thử bắt đầu ở 4 × `column_idx` với `cfg_wpc` = 4 (mục 11.1).
- Chu kỳ k = 0 … `cfg_wpc − 1` của token:
  - địa chỉ = `weight_base_addr + k`;
  - `beat_psum_addr[p] = k × PM + p`;
  - `beat_lane_en[p] = (k × PM + p < cfg_m0)`;
  - `beat_last = tok_last & (k == cfg_wpc − 1)`.
- `tok_ready = (k == cfg_wpc − 1) | rảnh`: nhận token sau đúng ở beat cuối, nên không có chu kỳ trống.
  - `cfg_wpc = 1` (M0 ≤ PM): mỗi chu kỳ một token. Bộ đọc iact theo được nhờ đọc SPad 1 ô mỗi chu kỳ.
- Không có SPad địa chỉ weight. Phía ghi là bộ đếm địa chỉ đơn giản (đường `!SPARSITY_EN` sẵn có của `data_pipeline_wght`, dòng 511–574).
- Layout Python: mỗi cột đệm tới biên word (`encode_dense`), thứ tự cột theo `column_idx`. Đây đúng là luồng weight 16 bit của bản dense hôm nay.

### 5.2 Chế độ CSC (`WGHT_SPARSITY_EN = 1`, giữ cho bản (1,1))

- Cột c = `tok_col` nằm trong [A[c − 1], A[c]), riêng c = 0 là [0, A[0]). A là SPad địa chỉ weight; nó lưu **con trỏ cuối** của mỗi cột (word), đã đo ở mục 11.1. "Zero-case" của LOADING_3 chính là c = 0.
- SPad 1 cổng, nên đầu / cuối của **token kế tiếp** (ô 2 của FIFO) được đọc trong lúc phát cột hiện tại, như `wght_data_start_pre` / `end_pre` hôm nay.
- Đo được: giữa hai cột liên tiếp FSM sparse hôm nay không có chu kỳ trống (cột ≥ 3 word). P-B phải giữ như vậy. Cột 1 word cần kiểm riêng.
- `beat_psum_addr[p]` = tích luỹ overhead của làn (`wght_data_spad_oh_acc`, dòng 905–911) + base của cột. `beat_lane_en[p]` = 0 với ô FILLER / ô đệm.
- `cfg_raw_wght` giữ nguyên quy ước "lưu mọi word" của FC / GEMM. Phần ghi chính là `data_pipeline_wght` hiện tại.

## 6. `pe_mac_unit`

### 6.1 Pipeline (giữ đúng như hôm nay)

| Chu kỳ | Việc |
|---|---|
| t (beat) | `beat_wght` × `beat_iact` vào bộ nhân (có thanh ghi); phát địa chỉ đọc psum = `beat_psum_addr` |
| t + 1 | Tích và psum đọc ra có mặt; bộ cộng tính tích + (psum, giá trị chuyển tiếp, hoặc 0 nếu `used` = 0) |
| t + 2 | Tổng (có thanh ghi) được ghi vào psum SPad ở địa chỉ trễ 2 tầng (`psum_spad_addr_delay` → `psum_spad_addr_w`) |

### 6.2 Xung đột đọc-sau-ghi

Một địa chỉ psum lặp lại sau d beat thì:
- **d = 1:** lấy đầu ra bộ cộng đưa thẳng vào đầu vào bộ cộng (`reuse_adder_data`, dòng 864–872).
- **d = 2:** lấy thanh ghi chuyển tiếp (`reuse_psum_spad` / `reused_data`). SPad đọc khi đang ghi cùng ô sẽ trả giá trị cũ.
- **d ≥ 3:** đọc SPad bình thường.

Cách đo và thứ tự ưu tiên:
- d tính theo **chu kỳ (tầng pipeline)**, so địa chỉ của từng tầng đang bay với địa chỉ đọc của beat mới. Vì vậy xen kẽ địa chỉ kiểu A, B, A tự được xử lý: hai lần A cách nhau 2 chu kỳ, dùng đường d = 2.
- Khi cả hai cùng khớp, **lấy kết quả mới nhất**: đầu ra bộ cộng trước, rồi thanh ghi chuyển tiếp, rồi SPad. Đây đúng là thứ tự của `adder_summand_1` hôm nay (dòng 883–888).
- Đo được: cả hai cùng khớp ở 92 chu kỳ (M0 = 2) và 174 chu kỳ (M0 = 8), mục 11.3.

Thêm vài quy tắc:
- Khi `SERIAL = 0` phải có chuyển tiếp chéo làn, như hôm nay. Khi `SERIAL = 1` thì mỗi làn có SPad psum riêng, chỉ cần chuyển tiếp cùng làn.
- Với weight dense, mọi token đều chạm cùng các địa chỉ, nên d = `cfg_wpc`. Khi M0 ≤ 4 thì d ≤ 2: chính là ca của lỗi #46. Vì vậy cả hai đường chuyển tiếp là **bắt buộc**, có test riêng.
- Khối MAC không dừng (`beat_ready = 1`), nên không cần hàng đợi. Lý do:
  - SPad psum là SPad 2 cổng (một cổng đọc, một cổng ghi riêng);
  - lần ghi trùng địa chỉ với lần đọc cùng chu kỳ bị chặn (dòng 918–920), và giá trị mới đi qua đường chuyển tiếp rồi được ghi ở lần sau;
  - nên đường ghi không bao giờ "nghẽn". Bất biến đúng để kiểm ở mục 11.2.

### 6.3 Còn lại

- Bitmap "lần cộng đầu" `used[p][addr]`:
  - được xoá khi có `pass_start` (như IDLE → LOADING_1 hôm nay);
  - được bật khi ghi với `beat_lane_en[p]` = 1;
  - `use_psum` = 0 ở lần đầu, nên không đọc giá trị cũ.
- Đọc ra (SEND): giữ đúng hôm nay (dòng 1590–1740).
  - Đọc tuần tự psum SPad, cộng `psum_data_i` của PE bên dưới, đưa ra `psum_data_o`.
  - `psum_enable_o` trễ 2 chu kỳ khi `SERIAL = 1`.
  - `SERIAL = 1`: hai SPad của hai làn đọc cùng địa chỉ rồi qua `adder_tree`; ô trống của làn kia cộng 0.
  - PE ở IDLE hoặc EMPTY chỉ chuyển psum đi qua.
- Chọn `USE_DSP` (`dsp_unit`) giữ như hôm nay.
- `mac_idle` = không còn beat nào ở t + 1 / t + 2.

## 7. Thời gian mong đợi (chế độ (1,0), M0 = 16, PM = 2, `cfg_wpc` = 8)

```
chu kỳ        0    1    2    3 ... 10   11   12 ... 18   19   20   21
pass_start    █
iact: SPad    A    D0   D1   (FIFO đầy, chờ)
tok           ·    ·    T0───────────────►T1─────────────►T2 ...
wght: addr              b0+0 ... b0+7     b1+0 ... b1+7   b2+0
beat                         w0 ...  w7   w0'  ...  w7'   ...       (liền, không trống)
mac: ghi psum                     (beat + 2)
```

| | Hôm nay (FSM sparse) | P-B, ước lượng |
|---|---|---|
| Khởi động mỗi lượt | 5 chu kỳ (LOADING_1–5) | 2 (iact) + 1 (địa chỉ weight) = 3 |
| Giữa hai activation | có bước tìm cột qua SPad địa chỉ weight | 0 chu kỳ trống (dense), như hôm nay hoặc tốt hơn (CSC) |
| Cuối lượt | WAIT_TO_SEND_PSUM bật ready ngay | DRAIN 2 chu kỳ, rồi bật ready như hôm nay |

Số chu kỳ thật chỉ có sau khi mô phỏng. Phần nạp lại weight (98 chu kỳ mỗi lượt) không đổi ở S2 / S3; nó là việc của S4 (`2026-11-30_weight_path_redesign.md`).

## 8. Mở rộng sau (không thuộc S2 / S3)

- **Đệm đôi SPad** (bậc 2 của thiết kế lại):
  - `beat_ready` và `tok_ready` cho phép khối nạp lượt sau trong lúc đang tính;
  - các khối chỉ cần thêm một bit bank;
  - `pe_ctrl` thêm trạng thái "đã có lượt kế".
- **Giữ weight trong PE:** địa chỉ = `pass_bank_base` + `base`, với `pass_bank_base` lấy từ cấu hình lượt.
- **`PARALLEL_MACS` = 4:** ở chế độ dense chỉ cần đổi PM. Khối MAC cần SPad psum đủ cổng, hoặc tách bank theo làn như `SERIAL`.
- **Iact lưu dense nhưng bỏ qua giá trị 0 lúc đọc:** bộ đọc dense bỏ mục bằng 0. Nó có `cfg_wpc` chu kỳ để tìm mục khác 0 kế tiếp, nên bỏ qua được số 0 mà không cần định dạng CSC trên đường ghi ngược. Đây là một hướng có thể làm đơn giản đường iact; cần đo.

## 9. Kiểm chứng

| Mức | Cách | Điều kiện đạt |
|---|---|---|
| Khối iact | cocotb + mô hình Python (bộ mã hoá CSC của `iact_stream_mapper`): ghi luồng, đọc token | Token đúng giá trị / index / last, idx tăng dần, 1 token / chu kỳ khi FIFO trống |
| Khối weight | cocotb + `conv_wght_encoding` (CSC) / `encode_dense` + `wght_pipeline_model` | Beat đúng weight, địa chỉ psum, mặt nạ làn (M0 lẻ), 0 chu kỳ trống ở dense, `cfg_wpc` 1 … 8 |
| Khối MAC | cocotb, chuỗi beat ngẫu nhiên có địa chỉ lặp ở khoảng cách 1, 2, 3, 4, mặt nạ làn ngẫu nhiên, so với bộ cộng Python; đọc ra có `psum_data_i` | Tổng đúng, mỗi tích cộng đúng một lần |
| PE | So `pe_b` với `PE` cũ trên cùng chuỗi lượt ngẫu nhiên ở (1,1) / (0,0) | Đầu ra giống từng bit, chu kỳ ≤ |
| Hệ thống | Hồi quy 254 test ở 3 bản dựng (`USE_PE_B`); 12 ca mốc; Bảng 3; MNIST 4 hàm; các lần chạy layout dense của bước 2 làm tham chiếu cho (1,0). Phép quét dài chạy bằng `OPENEYE_SIM=verilator` | Như cột trên; lint; Vivado (LUT / FF / timing của PE) |

## 10. Trả lời O1–O5 (2026-11-30)

Cách trả lời: đọc mã và đo bằng probe chỉ quan sát (`2026-11-30_pe_b_checks/`). RTL và testbench không đổi.

| # | Câu hỏi | Trả lời | Bằng chứng |
|---|---|---|---|
| O1 | Quy ước tag 0, ý nghĩa SPad địa chỉ | **`raw_tag` = vị trí 0-based** của activation trong lượt (đếm cả số 0); **`column_idx` = `raw_tag`**. SPad địa chỉ weight A lưu **con trỏ cuối** của mỗi cột: cột c = [A[c − 1], A[c]), c = 0 là [0, A[0]). "Zero-case" = c = 0; tag 0 và tag 1 cùng đọc ô A[0] nhưng một cái dùng nó làm điểm cuối, cái kia làm điểm đầu, nên không xung đột. IACT ADDR SPad lưu số mục khác 0 tích luỹ theo từng nhóm C0 vị trí; ô `cfg_iact_addr_max − 1` là tổng N | Mục 11.1: Conv 8×4×4 → 16 và 8×4×1 → 16, 40 % input bằng 0 |
| O2 | `SERIAL = 0` | **Bỏ khỏi `pe_b`** (generate `$error` nếu `SERIAL = 0`). Luồng FPGA luôn `SERIAL = 1` (`OpenEye_FPGA.v` dòng 136 → 3329). `OpenEye_Parallel.v` dòng 790–793 ghi rõ chế độ song song thiếu bộ sinh địa chỉ. Chỉ `test/cocotb_parallel/` (đã cũ, README mục 5.7) dùng `SERIAL = 0`, và vẫn chạy được với PE cũ | đọc mã |
| O3 | Độ sâu SPad weight, RAMB18 | Mỗi PE: **1 RAMB18E2**, chỉ chứa SPad dữ liệu weight. Các SPad khác (iact, psum, địa chỉ weight) là LUTRAM. Vivado ánh xạ bộ nhớ thành **256 × 24** (192 làm tròn lên 2^8), **ghép cả hai cổng**: A 256 × 18 + B 256 × 6. Dùng 6.144 / 18.432 bit (33 %), độ sâu 256 / 1024 (25 %). Chi tiết ở mục 11.6 | `ram_pe_excerpt.txt` (`report_ram_utilization -detail`, checkpoint đã route 22/11) |
| O4 | GEMM / FC | PE **không có logic riêng** cho FC / GEMM, ngoài bit `raw_wght` (cấu hình, chỉ đi vào `data_pipeline_wght`). `gemm_mode` chỉ đổi cách chọn iact ở `PE_cluster.v` dòng 303, bên ngoài PE. `SYSTOLIC_GEMM_EN` luôn 0 trong luồng FPGA (`OpenEye_Cluster` / `OpenEye_Parallel` không truyền), nên `pe_b` giữ các cổng pass-through và buộc chúng về 0. Ở (1,0), FC đi qua khối weight dense như Conv | đọc mã |
| O5 | Thời điểm bật ready, `EMPTY_PASS_HOLD` | Giữ y hệt hôm nay: ready xuống ở chu kỳ sau `compute_pe`; ready lên **ngay khi phát beat cuối** (bỏ trạng thái DRAIN: mục 3); EMPTY giữ 16 chu kỳ | Mục 11.5: lần ghi psum cuối ở +1, đọc ra sớm nhất ở +5 so với lúc vào WAIT_SEND (4.768 lượt × PE) |

## 11. Kiểm tra các điểm góp ý 3.1–3.4 và RAMB18 (đo trên RTL dev, Icarus, seed 1)

### 11.1 Quy ước chỉ số (3.1)

Phân biệt ba đại lượng:

| Tên | Là gì | Đo được |
|---|---|---|
| `raw_tag` | 4 bit [11:8] của ô IACT DATA SPad (`transmission_counter_delay` của `data_pipeline_iact`) | = vị trí 0-based trong luồng của lượt |
| `column_idx` | Chỉ số cột weight | = `raw_tag`, không chuẩn hoá |
| `weight_base_addr` | Word đầu của cột | Dense: `column_idx × ⌈M0/PM⌉`. CSC: A[`column_idx` − 1], hoặc 0 khi `column_idx` = 0 |

Ví dụ PE (cluster 0 0, cột 1, hàng 0), Conv 8×4×4 → 16, 40 % input bằng 0:
- 12 vị trí vào; các giá trị khác 0 nằm ở vị trí 4, 6, 7, 8, 9, 11, và tag ghi vào SPad đúng là 4, 6, 7, 8, 9, 11.
- A = 4, 8, 12, 16, 20, 24, 28, 32, 35, 39, 43, 47. Mỗi cột 4 word; riêng cột 8 có 3 word vì có weight 0.
- Vết đọc trong lúc tính: tag 4 đọc A[3] = 16 rồi A[4] = 20, tức word 16–19; tag 8 đọc 32–34; tag 11 đọc 43–46.
- 23 beat liền nhau, không có chu kỳ trống giữa các cột.
- Lượt bắt đầu ở chu kỳ 582, beat hợp lệ đầu tiên ở 587: đúng 5 chu kỳ LOADING.

Kết luận: **dùng thẳng `column_idx × L` là đúng ở chế độ dense**, vì `column_idx` = `raw_tag`. Phải tránh viết `(raw_tag − 1) × L`: số − 1 trong RTL chỉ là địa chỉ đọc con trỏ đầu của cột trong SPad con trỏ cuối.

Ca 1 channel (8×4×1 → 16) cùng quy ước: tag 1 và 2 ứng với các vị trí 1 và 2.

### 11.2 `beat_ready = 1` và bất biến của đường psum (3.2)

| Layer | M0 mỗi PE | Beat MAC (2 làn) | Lần ghi psum thực hiện | Lần ghi bị chặn (đọc trùng địa chỉ cùng chu kỳ) |
|---|---:|---:|---:|---:|
| Conv 8×4×4 → 16 | 8 | 4.114 | 8.580 | 0 |
| Conv 8×4×4 → 4 | 2 | 1.092 | 802 | 1.566 |

Đẳng thức N MAC nhận = N MAC xong = N lần ghi psum **không đúng với RTL hôm nay**, dù kết quả PASS, vì hai lý do:
- FSM ghi ở mọi chu kỳ tính, kể cả beat không hợp lệ: số lần ghi nhiều hơn số MAC.
- Lần ghi trùng địa chỉ với lần đọc cùng chu kỳ bị chặn (dòng 918–920). Giá trị mới đi qua đường chuyển tiếp và được ghi ở lần sau, nên với M0 nhỏ số lần ghi ít hơn số MAC.

Bất biến nên kiểm trong mô hình và trong `pe_b`:
1. Số tích được cộng bằng số làn MAC hợp lệ đã nhận: N_MAC_accepted = N_products_added.
2. Với mỗi địa chỉ psum, giá trị trong SPad lúc đọc ra = tổng các tích của địa chỉ đó (cộng psum của PE dưới).
3. Không có tích nào nằm lại trong pipeline khi bắt đầu đọc ra (`mac_idle`).

`beat_ready = 1` đúng vì đường ghi không thể nghẽn:
- SPad psum có cổng đọc và cổng ghi riêng;
- xung đột cùng ô được giải bằng chuyển tiếp và việc chặn lần ghi, chứ không bằng dừng pipeline.
- Ở S2, `pe_b` giữ đúng cơ chế này. Nếu muốn ghi ở mọi chu kỳ (không chặn), phải chứng minh lại ở S4.

### 11.3 Thứ tự ưu tiên chuyển tiếp (3.3)

- Hai đường cùng khớp thật sự xảy ra: 92 chu kỳ (M0 = 2) và 174 chu kỳ (M0 = 8).
- RTL đã ưu tiên kết quả mới nhất (`adder_summand_1`, dòng 883–888): chưa có `use_psum` thì 0, rồi đến đầu ra bộ cộng (d = 1), rồi thanh ghi chuyển tiếp (d = 2), rồi SPad. `pe_b` giữ đúng thứ tự này.
- "Khoảng cách" là khoảng cách theo chu kỳ giữa các tầng pipeline, so bằng địa chỉ. Một chuỗi xen kẽ A, B, A dùng đường d = 2 cho A. Vì beat đi 1 mỗi chu kỳ, theo chu kỳ hay theo beat là như nhau; so địa chỉ ở từng tầng chính là "theo lần cập nhật cùng địa chỉ" mà góp ý đề nghị.

### 11.4 FIFO sâu 2 (3.4)

`fifo_model.py` là mô hình chu kỳ, khớp với thông số ở mục 4–5:
- SPad trễ 1 chu kỳ;
- quy tắc đặt chỗ trước khi phát lệnh đọc;
- khối weight nhận token ở beat cuối;
- có tuỳ chọn để khối MAC dừng ngẫu nhiên.

Đã chạy 136 tổ hợp (N = 0…16 × `cfg_wpc` = 1…8) cho mỗi biến thể. Có backpressure 30 % thì chạy 3 seed mỗi tổ hợp. Kết quả trong `fifo_model.txt`:

| Sâu | Quyết định đọc | Lỗi (mất / lặp / sai thứ tự / sai `last` / tràn) | Chu kỳ trống lớn nhất | Beat đầu tiên |
|---:|---|---:|---:|---|
| 1 | tổ hợp (dùng `tok_ready` cùng chu kỳ) | 0 | 0 | chu kỳ 3 |
| 1 | thanh ghi | 0 | **15** | chu kỳ 3 |
| **2** | **thanh ghi** | **0** | **0** | **chu kỳ 3** |
| 3 | thanh ghi | 0 | 0 | chu kỳ 3 |

Các ca góp ý nêu đều nằm trong phép quét này:
- hai token liên tiếp: `cfg_wpc` = 1;
- luồng có khoảng trống: backpressure;
- word cuối của cột;
- `last` ngay sau token cuối;
- FIFO đầy trong khi bộ đọc vẫn đọc: bộ đọc chỉ phát lệnh khi còn chỗ, nên không bao giờ tràn và con trỏ không lệch.

Chọn sâu 2, quyết định đọc qua thanh ghi.

### 11.5 Ranh giới lượt (O5)

`probe_ready.py` đo trên 176 lượt × PE (Conv 8×4×4 → 16) và 4.592 (Conv 14×14×16 → 32), kể từ lúc rời CALCULATING:
- lần ghi psum cuối luôn ở +1 chu kỳ;
- `psum_enable_i` sớm nhất ở +5 (phân bố 5 … 35).

Vì vậy:
- Không cần trạng thái DRAIN.
- Ready bật ngay ở beat cuối, như hôm nay. Nếu thêm DRAIN thì mỗi lượt chậm 2 chu kỳ.
- Assertion mô phỏng: khoảng cách từ beat cuối tới `psum_enable_i` phải ≥ 3.

### 11.6 RAMB18: dung lượng bit hay tài nguyên vật lý (góp ý về đính chính)

Góp ý đúng: con số "dư 4 lần" chỉ là dung lượng bit. Báo cáo Vivado cho thấy:

| | Giá trị |
|---|---|
| Primitive | 1 RAMB18E2 mỗi PE (48 trong thiết kế), chỉ chứa SPad dữ liệu weight |
| Bộ nhớ suy ra | 256 × 24 (RTL 192 dòng, địa chỉ 8 bit nên Vivado cấp 256) |
| Ánh xạ | **A: 256 × 18 + B: 256 × 6**, tức cả hai cổng đều dùng để ghép thành 24 bit |
| Bit dùng | 6.144 / 18.432 (33 %); độ sâu 256 / 1024 (25 %) |

Hệ quả cho thiết kế:
- Còn khoảng 2/3 dung lượng bit, nhưng **không còn cổng rảnh**. Muốn đọc và ghi cùng lúc (đệm đôi, giữ weight trong PE) với ô 24 bit thì phải thêm BRAM.
- Với weight 8 bit gốc (word 16 bit = PM × 8, nằm gọn một cổng ≤ 18 bit): SPad dùng một cổng, nên **cổng B rảnh** cho ghi song song.
- Độ sâu khi đó lên tới 1024 word (16 kbit). Đây là thêm một lý do định lượng cho bậc 2 và cho (1,0).
- Kết luận cuối vẫn phải lấy từ Vivado sau khi sửa RTL.
