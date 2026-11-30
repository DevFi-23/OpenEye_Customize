# Tách SPARSITY_EN thành hai cờ, một cho weight và một cho activation: các phương án (2026-11-30)

Đây chỉ là đề xuất: **tôi chưa sửa RTL hay Python**, mọi việc chờ bạn đồng ý. Mục tiêu theo thứ tự ưu tiên của bạn: code gọn và tốc độ, không ngại sửa nhiều.

Bối cảnh (các phép đo 18–30/11):
- Bỏ qua weight bằng 0 gần như không có giá trị với weight thật: 0–26 chu kỳ mỗi mạng MNIST, ≤ 0,2 % ở mạng Bảng 2.
- Bỏ qua activation bằng 0 lại là phần lợi chính trên mạng ReLU (MNIST −10 %, tính toán −26 % ở 80 % số 0).
- Một cờ `SPARSITY_EN` hiện bật hoặc tắt cả hai cùng lúc. Cấu hình đáng có nhất là **activation sparse + weight dense 8 bit**, nhưng hiện chưa dựng được.

## 1. Cờ đang được dùng ở đâu (dev `52b110f`)

### RTL: 9 file, khoảng 70 chỗ

| Nơi | Thuộc về | Dùng để |
|---|---|---|
| `OpenEye_FPGA.v`: `FINAL_DATA_IACT_BITWIDTH` | activation | Độ rộng iact 12 / 8 bit trong bộ đệm và bộ chuyển đổi |
| `OpenEye_FPGA.v`: `FINAL_DATA_WGHT_BITWIDTH` | weight | Hàng của bộ đệm weight 288 / 192 bit, 5 / 3 word DMA |
| `iact_stream_constructor.v`, `data_pipeline_iact.v` | activation | Mã hoá CSC của iact; lưu mọi word khi dense |
| `data_pipeline_wght.v` (14 chỗ) | weight | Giải mã overhead, biên cột, SPad địa chỉ weight, quy ước "word toàn 0" |
| `PE_cluster.v`: `TRANS_BITWIDTH_IACT` / `TRANS_BITWIDTH_WGHT` | mỗi cái một loại | Độ rộng làn tới PE (24 / 16 bit) |
| `PE.v`: unpack iact, SPad địa chỉ iact | activation | |
| `PE.v`: unpack weight, SPad địa chỉ weight, `gen_sparse_psum_addr` (địa chỉ psum lấy từ overhead weight) | weight | |
| `PE.v`: `gen_sparse_wght_addr` | **cả hai** | Cột weight của một iact khác 0: lấy vị trí của iact (`iact_data_spad_oh − 1`), đọc SPad địa chỉ weight lấy đầu cột (LOADING_1–5), rồi lấy cuối cột |
| `PE.v`: `gen_sparse_fsm` (khoảng 740 dòng) / `gen_dense_fsm` (khoảng 430 dòng) | cả hai | Hai FSM riêng: sparse duyệt iact khác 0 và cột CSC; dense duyệt mọi iact, mọi weight |
| `OpenEye_Parallel.v`, `OpenEye_Cluster.v` | truyền xuống | |

### Python: 6 file, khoảng 50 chỗ, cộng 7 file test đặt `SPARSITY_EN`

| Nơi | Thuộc về |
|---|---|
| `open_eye_parameters.py`: `IACT_WOH_Bitwidth`, `WGHT_WOH_Bitwidth`, độ rộng truyền | mỗi cái một loại |
| `iact_stream_mapper.py` | activation |
| `wght_stream_mapper.py`, `conv_wght_encoding.py` (CSC hay layout dense), `check_dense_wght_slots` (#48) | weight |
| `vh_file_creator.py` (ghi `SPARSITY_EN` vào các file `.vh`), `rtl_test_utils.py` (nhãn layout của profiler) | cả hai |

Python đã có sẵn đường mã cho cả hai định dạng của mỗi toán hạng:
- luồng iact sparse lấy từ bản dựng sparse;
- luồng weight 16 bit theo layout dense lấy từ bản dựng dense.

**Phần còn thiếu là PE**: chưa có FSM nào duyệt iact khác 0 mà đọc weight theo layout dense.

Diện tích phía weight (Yosys, một PE, `2026-11-11_mixed_mode/pe_area.sh`):

| | sparse | dense |
|---|---|---|
| `data_pipeline_wght` | 257 LUT / 146 FF | 107 LUT / 69 FF |
| SPad địa chỉ (iact + weight) | 34 ô LUTRAM | 17 ô LUTRAM |
| Logic riêng của PE | 513 LUT | 410 LUT |

## 2. Cách tách tham số

| | Phương án | Ưu | Nhược |
|---|---|---|---|
| T1 | **Hai tham số dựng** `IACT_SPARSITY_EN`, `WGHT_SPARSITY_EN`; mặc định bằng `SPARSITY_EN`, để mọi script và test cũ chạy nguyên | Rõ nghĩa ở từng chỗ dùng; bản dựng cũ (1,1) / (0,0) giữ nguyên; kiểm được khớp từng chu kỳ | Thêm một tham số qua 5 tầng module (sinh tự động qua `vh_file_creator`) |
| T2 | Một tham số nhiều giá trị `SPARSITY_MODE` (0 dense, 1 chỉ iact, 3 cả hai) | Một núm điều khiển | Khó đọc ở từng chỗ dùng, vẫn phải giải ra hai cờ |
| T3 | Chọn lúc chạy theo layer (cờ regmap iact_csc / wght_csc) | Linh hoạt theo layer | Phải giữ phần cứng cho cả hai định dạng: ô 12 bit, bộ giải mã, SPad địa chỉ. Đó chính là P1-A mà bạn đã gạt; tốn diện tích, không tối ưu |

**Chọn T1.**
- Tổ hợp (activation dense, weight CSC) không có ích (lớp đầu ít số 0 ở input, và weight 0 không đáng bỏ qua), nên bị chặn lúc dựng: RTL dùng `$error` trong generate, Python báo `ValueError`.
- Riêng phương án P-B ở mục 3 thì tổ hợp này tự có, không tốn thêm.

## 3. Cách sửa PE (chỗ quyết định)

| | Phương án | Đổi gì | Code | Tốc độ |
|---|---|---|---|---|
| P-A | **Sửa tại chỗ**: thêm nhánh generate `WGHT_SPARSITY_EN = 0` vào FSM sparse | Đầu cột = vị trí iact × ⌈M0 / PM⌉, cuối cột = đầu + ⌈M0 / PM⌉ (tính thẳng, không đọc SPad địa chỉ); địa chỉ psum = chỉ số filter như FSM dense; bỏ SPad địa chỉ weight; `data_pipeline_wght` chỉ còn bộ đếm ghi | Vẫn hai FSM (khoảng 1.170 dòng trùng lặp), thêm nhánh vào FSM 740 dòng vốn đã khó đọc | Bỏ đọc SPad địa chỉ ở LOADING_2–4 và phần lấy trước đoạn kế trong CALCULATING. Lợi nhỏ (FSM sparse hiện chậm hơn dense khoảng 3 % khi input không có số 0) |
| **P-B** | **Tái cấu trúc PE thành khối theo toán hạng**: khối iact (duyệt CSC hoặc dense, xuất {giá trị, vị trí, hết lượt}), khối weight (theo vị trí xuất các word của cột: CSC qua SPad địa chỉ, hoặc dense bằng địa chỉ tính thẳng), khối MAC / psum (chung), một FSM điều khiển duy nhất | Viết lại `PE.v` (2.497 dòng) thành 4 module nhỏ; `data_pipeline_iact/wght` gộp vào khối tương ứng | Một FSM thay cho hai, mỗi khối kiểm riêng được (cocotb theo khối); cả 4 tổ hợp tự có | Các khối nối qua FIFO ngắn nên lấy trước được cột / iact kế tiếp trong lúc MAC chạy, bỏ khoảng trống giữa các iact và 5 chu kỳ LOADING mỗi lượt. Quan trọng hơn: là nền cho các bước tốc độ lớn đã đo (giữ weight trong PE, SPad iact đệm đôi: −31…−34 % mỗi layer conv; `PARALLEL_MACS` 4) |
| P-C | Thêm FSM thứ ba "iact sparse / weight dense" bên cạnh hai FSM cũ | Chép FSM sparse rồi sửa | Ba FSM trùng nhau: tệ nhất cho code | Như P-A |

**Chọn P-B.** Đây là phương án đúng mục tiêu "code gọn và tốc độ": bỏ trùng lặp, và mọi tối ưu lớn về sau (bậc 2 của `2026-11-30_weight_path_redesign.md`) đều cần các khối tách rời.

P-A nhanh hơn để có kết quả đầu tiên, nhưng phần sửa trong FSM sparse sẽ phải viết lại khi làm P-B. Vì vậy chỉ nên làm P-A nếu cần số đo sớm.

## 4. Các bước (mỗi bước có điểm kiểm)

| Bước | Nội dung | Điểm kiểm |
|---|---|---|
| S1 | T1 ở mọi nơi ngoài PE (RTL top / cluster / pipeline, Python, `vh_file_creator`, test). Trong PE, hai cờ tạm gộp lại; chỉ cho (1,1) và (0,0) | Hồi quy 254 test, 12 ca mốc, Bảng 3: **giống từng chu kỳ** ở cả hai bản dựng (chứng minh việc tách chỉ là đổi tên); lint |
| S2 | P-B: PE thành khối theo toán hạng, vẫn chỉ (1,1) / (0,0) | Kết quả giống từng bit. Số chu kỳ: lần đầu giữ y hệt để dễ so (khớp chu kỳ là kiểm mạnh nhất); bản lấy trước làm ở S4. Test cocotb cho từng khối. Vivado (timing, diện tích PE) |
| S3 | Bật (1,0). Python: luồng weight dense 16 bit (đường đã có của bản dense), cột đệm tới biên word (`encode_dense`, nên #48 hết lý do), luồng iact sparse (đường đã có) | Hồi quy ở ba bản dựng; MNIST 4 hàm, Bảng 2 16 cấu hình: so với sparse hôm nay. Kỳ vọng `load_wght` −40 % (MNIST −7,1 … −7,9 %, Bảng 2 −2,6 … −13,5 %: số đo ở bước 2 ngày 18/11), diện tích ước lượng −150…−200 LUT / −80 FF mỗi PE (−7…−10k LUT cả chip, cần Vivado), hàng bộ đệm weight 288 → 192 bit |
| S4 | Các bước tốc độ trên nền P-B: lấy trước giữa các iact; bậc 1 (DMA chỉ chở làn khác nhau); bậc 2 (giữ weight trong RAMB18, SPad iact đệm đôi); `PARALLEL_MACS` 4 | Từng bước đo bằng profiler và probe (`2026-11-30_wght_send/`) |

Lưu ý:
- Bản (1,1) (weight CSC) được giữ trong P-B như một khối weight thứ hai, để so sánh và dùng cho model đã prune. Nếu về sau không cần thì bỏ nó: còn gọn hơn.
- Từ S1, các phép quét dài chạy bằng Verilator (`OPENEYE_SIM=verilator`, `2026-11-30_verilator.md`); hồi quy vẫn chạy Icarus.
