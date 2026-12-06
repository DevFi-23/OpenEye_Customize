# VGG16-CIFAR: các nguyên nhân chặn và đề xuất (2026-12-06)

Tiếp theo bước 1 (`2026-12-05_vgg16_capacity.md`). Câu hỏi: dev bị chặn ở đâu khi chạy VGG16-CIFAR10, nguyên nhân gốc là
gì, và giải pháp tốt nhất (Python hay RTL). **Chỉ phân tích và đề xuất; chưa sửa RTL hay Python của toolchain.**

Nền tảng như bước 1: nền MNIST (CR 2 × CC 2, X 4, Y 3, `NUM_GLB_IACT` 1, `NUM_GLB_PSUM` 4, DMA 64, bộ đệm weight 8.192
hàng), chế độ (1,0), `QUANT_AMOUNT` = số filter lớn nhất của model.

## 1. Cách tìm

Bước 1 chạy các phép kiểm tra sẵn có của mapper (`check_*`). Hôm nay thêm hai cách để tìm cả những giới hạn **chưa có
phép kiểm tra**:

1. **Mọi trường thanh ghi** (`2026-12-06_vgg16_blockers/fields.py` → `fields.txt`). `pack_registers` cắt giá trị theo độ
   rộng trường mà không báo lỗi, nên một giá trị quá lớn tới RTL ở dạng đã cắt và layer sai âm thầm. Script dựng
   `LayerParameters` của từng layer như testbench, gọi `write_working_parameters` của mapper (tắt các phép kiểm tra, thay
   `pack_registers` bằng bộ ghi) và so từng giá trị với độ rộng trong `regmap.yaml`. Để tách trường tràn vô hại, chạy
   cùng script trên model đã đúng từng bit trên RTL (MNIST đã huấn luyện): trường nào cũng tràn ở đó thì RTL không dùng
   phần bị cắt.
2. **Bộ đếm trong RTL hẹp hơn trường** (đọc RTL theo từng trường bị nghi), rồi **mô phỏng** để xác nhận
   (`2026-12-06_vgg16_blockers/run_channels.py`).

## 2. Các nguyên nhân chặn

Số layer theo thứ tự của testbench (Dense bỏ `Flatten`): 0 Conv 32×32×4→64 (3 channel đệm thành 4), 1 Conv 32×32×64→64,
2 Pool, 3–4 Conv 16×16 (64/128→128), 5 Pool, 6–8 Conv 8×8 (128/256→256), 9 Pool 8×8×256, 10–12 Conv 4×4 (256/512→512),
13 Pool 4×4×512, 14–16 Conv 2×2×512→512, 17 Pool 2×2×512, 18 Dense 512→10.

| # | Nguyên nhân | Layer bị chặn | Có phép kiểm tra? | Nguyên nhân gốc |
|---|---|---|---|---|
| **B1** | Bộ đệm weight chứa cả layer (#29) | 3, 4, 6, 7, 8, 10, 11, 12, 14, 15, 16 (11 conv) | Có (`check_wght_buffer`) | `GET_WGHT` nạp **mọi** lượt weight của layer vào bộ đệm 8.192 hàng × 288 bit trước khi tính. Mỗi lượt của mọi conv VGG16 đúng **96 hàng**; layer cần 64–1.024 lượt = 6.144–98.304 hàng. Hệ quả kéo theo: `trans_cycles_wght` (16 bit) tràn ở 10 layer (73.728–294.912 word DMA) |
| **B2** | Bộ đệm iact của mỗi cluster sâu 2^13 hàng (#37) | 1 (13.056 word), 11, 12 (9.216 word) | Có (`check_iact_buffer`) | Mỗi cluster có một `iact_stream_constructor` với RAM riêng `RAM_SP` sâu 2^`IACT_BUFFER_ADDR_WIDTH` = 8.192 hàng (`iact_stream_constructor.v:684`, 5 RAMB36 mỗi cluster theo Vivado 2026-12-02), giữ input của cả layer cho cluster đó. Các trường `iact_buffer_words_per_write`, `iact_write_limit_0`, `iact_write_inc_2` cùng độ rộng. Đây là giới hạn dung lượng thật, không chỉ là trường |
| **B3** | **Mới:** bộ đếm lô channel 5 bit | Conv có > 128 channel vào: 7, 8, 10, 11, 12, 14, 15, 16 (8 conv) | **Không** | `OpenEye_FPGA.v:566` `reg [4:0] iact_channels_counter`, so với `iact_channel_max_cycles − 1` (trường 8 bit; = channel / 4 ở Conv: 64 với 256 channel, 128 với 512). Bộ đếm quay về 0 sau 31, không bao giờ bằng 63 / 127: `iact_cycle_count` (lượt weight) và `iact_router_counter` không tăng. Xem mục 3 |
| **B4** | **Mới:** trường channel 8 bit ở pooling | Pool có ≥ 256 channel: 9, 13, 17 | **Không** | Ở pooling `iact_channel_max_cycles` = số channel (256, 512) > 255 của trường 8 bit; `psum_pipeline.v` đếm bằng `iact_channel_counter_reg [7:0]` |
| **B5** | Pooling input rộng ≤ 4 (#27) | 13 (4×4), 17 (2×2) | Có (`check_pooling_geometry`) | Chưa điều tra trong RTL (đo 2026-11-07: rộng 2 và 4 sai ở mọi chiều cao, 6 và 8 đúng; kết quả ghi lại vào bộ đệm iact sai). Ca tái hiện: `run25.py p4x4 Conv_Pool_Conv 3 CH=4 NF=4 W=4 H=4` |
| B6 | Bảng bias / lượng tử 512 mục | mọi layer có 512 filter | (tham số dựng) | `QUANT_AMOUNT` 512 thay 64 của bản MNIST: chỉ là tham số dựng, chưa đo tài nguyên |

Không chặn: Conv 0, Pool 2 và 5, Dense 512 → 10. Thời gian mô phỏng không phải vấn đề (bước 1: khoảng 10,4 M chu kỳ,
5–12 phút Verilator mỗi ảnh).

Trường tràn **vô hại** (cũng tràn ở MNIST đã đúng từng bit, và đã đọc RTL):

| Trường | Vì sao vô hại |
|---|---|
| `iact_write_inc_1` | Bước cộng địa chỉ: phép cộng theo modulo 2^13 cho cùng địa chỉ |
| `needed_x_cls_reg` (2 bit, giá trị 4) | Cổng `needed_x_cls_i` của `OpenEye_Parallel` không được dùng |
| `start_param_array` (4 bit, 255) | Thanh ghi `[CLUSTERS-1:0]`: cắt thành "mọi cluster", đúng ý |
| `psum_pagu_cs_limit_2` (4 bit) | Mức vòng này không đạt tới (MNIST 55 → 7 vẫn đúng) |
| `iact_channels_per_pe_next_layer` (4 bit) ở pooling trước Dense | MNIST 1.568 vẫn đúng; RTL chỉ so với 4 |
| `wght_cycles_reg`, `iact_needed_cycles` | Dây không được đọc trong RTL |

## 3. Kiểm chứng B3 bằng mô phỏng

`run_channels.py`: một Conv 8×4 (4 filter) qua testbench không sửa, bản mặc định, Icarus, dữ liệu ngẫu nhiên, seed 1.
Cả hai ca đều vừa bộ đệm weight và trường iact, chỉ khác số lô channel:

| Ca | `iact_channel_max_cycles` | Kết quả |
|---|---:|---|
| 128 channel (đối chứng) | 32 (bộ đếm đạt 31) | **PASS**, mọi output đúng từng bit (256.530 ns mô phỏng) |
| 256 channel | 64 (bộ đếm quay vòng ở 32) | **FAIL, sai âm thầm**: 97 / 128 output sai, không treo, không cảnh báo. Hàng y = 0 của mọi filter đúng, các hàng sau sai (lượt đầu đúng, các lượt sau dùng sai lô / lượt) |

B3 đã được xác nhận: mọi Conv có trên 128 channel vào đều cho kết quả sai trên dev hôm nay, không có phép kiểm tra nào
chặn. Không riêng VGG16: ResNet / MobileNet lớp sâu (256–1.024 channel) cũng gặp.

## 4. Giải pháp

### 4.1 Các phương án cho B1 (lớn nhất)

| Phương án | Thay đổi | Đánh giá |
|---|---|---|
| **R1. Nạp weight theo khối, bộ đệm làm vòng (chunked reload)** | RTL: FSM quay lại `GET_WGHT` sau K lượt (K = số lượt vừa bộ đệm, 8.192 / 96 = 85 ở nền MNIST), con trỏ đọc / ghi về đầu khối. Python: luồng DMA của layer xếp weight theo khối (khối 1 trước iact như hôm nay, các khối sau nối cuối luồng), thanh ghi K, thay `check_wght_buffer` bằng kiểm tra 1 lượt ≤ bộ đệm | **Đề xuất làm trước.** Bỏ giới hạn dung lượng cho mọi model (chỉ cần 1 lượt vừa bộ đệm). Layer vừa bộ đệm (K ≥ số lượt) chạy y như hôm nay, nên mọi mốc chu kỳ giữ nguyên. Tổng word DMA không đổi; mỗi khối thêm một lần dừng nạp (85 lượt mới dừng một lần) |
| R2. Nạp trước khối kế trong lúc tính (prefetch, W1 trong một layer) | RTL: bộ nạp weight riêng, bộ đệm 2 cổng (URAM có 2 cổng), FSM chính chỉ chờ khi khối kế chưa xong | Bước sau R1, cho hiệu năng: che `load_wght` (ước −8…−37 % ở 2026-11-29). Cần R1 trước (thứ tự luồng theo khối) |
| R3. Lưu mỗi lane weight một lần, phát cho các cluster khi đọc | RTL: bộ đệm giữ lane riêng, bộ định tuyến nhân bản | Giảm 2–4 lần số hàng và word DMA (ảnh ≥ 16 rộng ×4, 8×8 ×2). Riêng nó không đủ (512 → 512 vẫn 98.304 hàng ở 4×4, không nhân bản) |
| R4. Tăng `BUFFER_WIDTH_WGHT` | Tham số | Không đủ bộ nhớ: 98.304 hàng × 288 bit ≈ 28 Mb, ZU7EV có khoảng 38 Mb BRAM + URAM và đang dùng phần lớn cho bộ đệm khác. Upstream "giải" bằng 2^24 hàng trong mô phỏng (`Makefile`), không tổng hợp được |
| R5. Chia layer ở host | Python: mỗi nhóm filter thành một lần chạy, output ra DRAM, host ghép | Không cần RTL cho B1, nhưng không giải được B3 / B4 / B5, mỗi layer vòng qua DRAM, không còn là chạy trọn trên chip. Không đề xuất |

### 4.2 Đề xuất theo bước (chờ đồng ý)

| Bước | Nội dung | RTL / Python | Rủi ro, kiểm chứng |
|---|---|---|---|
| **V1** | Nới bộ đếm và trường: B3 `iact_channels_counter` 5 → 8 bit (cùng độ rộng trường); B4 trường `iact_channel_max_cycles` 8 → 10 bit và `iact_channel_counter_reg` của `psum_pipeline` 8 → 10 bit; B2 `IACT_BUFFER_ADDR_WIDTH` 13 → 14 (RAM của bộ dựng luồng iact sâu gấp đôi, các trường và bộ tạo địa chỉ theo): khoảng +5 RAMB36 mỗi cluster, +20 ở nền 2 × 2 (188 → khoảng 208 trên 312 của ZU7EV). Thêm phép kiểm tra Python cho mọi giới hạn mới, và **một phép kiểm tra chung trong `pack_registers`**: báo lỗi khi giá trị vượt trường, trừ danh sách trường vô hại ở mục 2 | RTL nhỏ (vài dòng, vài chục FF) + regmap + Python | Thấp. Test mới: Conv 256 channel, Pool 256 channel, Conv 32×32×64; hồi quy đầy đủ; mốc chu kỳ không đổi. Upstream đã đi cùng hướng cho B3 từ `b10db82` (04/11): tham số `CHANNEL_CYCLE_WIDTH` (12 bit) cho bộ đếm và trường; nên dùng cùng tên. Bộ đếm của `psum_pipeline.v` upstream vẫn 8 bit (B4 còn ở đó) |
| **V2** | Điều tra và sửa #27 (pooling input ≤ 4 rộng) | RTL (chưa biết chỗ) | Trung bình. Có sẵn ca tái hiện; sửa xong bỏ phép kiểm tra `check_pooling_geometry` cho chiều rộng |
| **V3** | R1: nạp weight theo khối | RTL FSM chính (`GET_WGHT`, con trỏ bộ đệm weight, bộ đếm lượt) + Python (thứ tự luồng, thanh ghi K, phép kiểm tra) + testbench (luồng một layer có nhiều đoạn weight) | Trung bình–cao, việc chính. Layer vừa bộ đệm phải giống hệt hôm nay (12 ca mốc, Bảng 3, hồi quy); layer nhiều khối kiểm bằng ca nhỏ với `BUFFER_WIDTH_WGHT` thấp (ví dụ 2^8 hàng) để có nhiều khối mà mô phỏng vẫn nhanh |
| **V4** | Chạy VGG16-CIFAR thật: model trong `data_create`, bản dựng `QUANT_AMOUNT` 512, Verilator, 3 chế độ, so tham chiếu | Python + testbench | Sau V1–V3. Đo tài nguyên bản `QUANT_AMOUNT` 512 trên Vivado |
| V5 | R2 (prefetch) và R3 (lane riêng): hiệu năng | RTL lớn | Sau V4, khi đã có số đo VGG16 thật |

Thứ tự đề xuất: **V1 → V2 → V3 → V4**, V5 sau. V1 có ích ngay cả khi không chạy VGG16 (mọi model > 128 channel, mọi
pooling ≥ 256 channel hôm nay sai âm thầm). Trong lúc làm V1–V3, các model thay thế của bước 1 (plain-20/32/56, VGG16
hẹp) vẫn chạy được: hôm nay chúng chỉ tràn các trường vô hại (`fields.txt`).

## 5. Tệp

| Tệp | Nội dung |
|---|---|
| `2026-12-06_vgg16_blockers/fields.py`, `fields.txt` | Mọi trường thanh ghi của từng layer so với độ rộng (MNIST, VGG16, VGG16 hẹp, plain-20, plain-56) |
| `2026-12-06_vgg16_blockers/run_channels.py`, `run_channels.txt` | Mô phỏng Conv 128 / 256 channel (B3) |
