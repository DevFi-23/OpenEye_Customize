# Bước 1: phân tích dung lượng VGG16-CIFAR (2026-12-05)

Câu hỏi: VGG16 cho CIFAR-10 có chạy được trên OpenEye (nền tảng MNIST) không, nếu không thì vì sao, và nên đo bằng
model nào thay thế. Chỉ dùng Python, không mô phỏng RTL.

## Cách làm

`2026-12-05_vgg16_capacity/capacity.py` dựng model bằng Keras (trọng số ngẫu nhiên), bỏ `Flatten` như testbench,
tạo `LayerParameters` theo đúng thứ tự của `OpenEye_FPGA_tb` (lớp cuối trước, đệm channel lớp đầu bằng
`channel_pad`), rồi chạy **từng** kiểm tra mà mapper chạy trước khi sinh luồng, mỗi kiểm tra riêng để một lớp liệt kê
đủ mọi lý do bị chặn:

- Conv (`ConvMapper`): `check_conv_geometry`, `check_wght_sets` (#39b), `check_full_passes` (#40),
  `check_dense_wght_slots` (#48), `check_wght_buffer` (#29), `check_iact_buffer` (#37).
- Pooling: `check_pooling_geometry` (#27).
- Dense: `check_dense_input` (#50), `check_wght_buffer` với độ dài luồng weight **thật** (`DenseWghtStreamMapper`).
  `LayerParameters.trans_cycles_wght` của Dense là công thức cũ, lớn gấp 3,6–6 lần (Dense 3136 → 10, chế độ (1,0):
  28.512 so với 4.752 từ luồng thật và cũng là số đo `load_wght`), nên không dùng nó.

Ba chế độ dựng (IACT, WGHT) = (1,1), (1,0), (0,0). Nền tảng của các phép đo MNIST (`test_profile.py`): CR 2 × CC 2,
`NUM_GLB_IACT` 1, X 4, Y 3, `BRANCHES` 1, `BUFFER_WIDTH` 12, DMA 64 bit, psum 20 bit, `BUFFER_WIDTH_WGHT` 13
(8.192 dòng), `QUANT_AMOUNT` = số filter lớn nhất của model.

Ước lượng chu kỳ (`summary.py`): MAC / 38 + số từ DMA của weight, hiệu chỉnh trên MNIST_REAL chế độ (1,0) (conv
14×14×32 → 64: đo 106.762, ước 104.280; conv 7×7×64 → 64: đo 56.602, ước 56.750). Với ảnh 4×4 và 2×2 hiệu suất PE còn
thấp hơn, nên số của VGG16 là cận dưới.

## Kết quả VGG16-CIFAR

13 conv 3×3 (64, 64, M, 128, 128, M, 256 ×3, M, 512 ×3, M, 512 ×3, M), Dense 512 → 10; 313,8 M MAC, 14,72 M weight.
**Bị chặn 14/19 lớp, ở cả 3 chế độ**, chỉ conv đầu, 2 pooling đầu, Dense qua được.

Chế độ (1,0) (cột DMA (1,1) để so: CSC cần 5/3 số từ):

| Lớp | Kích thước | MAC | Weight | Nhân bản | Dòng bộ đệm weight | Từ DMA (1,1) | Từ DMA (1,0) | Từ iact / lượt | Bị chặn |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| Conv | 32×32×4→64 | 2.359.296 | 2.304 | 4 | 384 | 1.920 | 1.152 | 816 | OK |
| Conv | 32×32×64→64 | 37.748.736 | 36.864 | 4 | 6.144 | 30.720 | 18.432 | 13.056 | iact_buffer (#37) |
| Pool | 32×32×64 | | | | | | | | OK |
| Conv | 16×16×64→128 | 18.874.368 | 73.728 | 4 | 12.288 | 61.440 | 36.864 | 3.456 | wght_buffer (#29) |
| Conv | 16×16×128→128 | 37.748.736 | 147.456 | 4 | 24.576 | 122.880 | 73.728 | 6.912 | wght_buffer (#29) |
| Pool | 16×16×128 | | | | | | | | OK |
| Conv | 8×8×128→256 | 18.874.368 | 294.912 | 2 | 24.576 | 122.880 | 73.728 | 3.840 | wght_buffer (#29) |
| Conv ×2 | 8×8×256→256 | 37.748.736 | 589.824 | 2 | 49.152 | 245.760 | 147.456 | 7.680 | wght_buffer (#29) |
| Pool | 8×8×256 | | | | | | | | OK |
| Conv | 4×4×256→512 | 18.874.368 | 1.179.648 | 1 | 49.152 | 245.760 | 147.456 | 4.608 | wght_buffer (#29) |
| Conv ×2 | 4×4×512→512 | 37.748.736 | 2.359.296 | 1 | 98.304 | 491.520 | 294.912 | 9.216 | wght_buffer (#29), iact_buffer (#37) |
| Pool | 4×4×512 | | | | | | | | pooling (#27) |
| Conv ×3 | 2×2×512→512 | 9.437.184 | 2.359.296 | 1 | 98.304 | 491.520 | 294.912 | 6.144 | wght_buffer (#29) |
| Pool | 2×2×512 | | | | | | | | pooling (#27) |
| Dense | 512→10 | 5.120 | 5.120 | | 288 | 1.440 | 864 | 144 | OK |

"Nhân bản" = ô weight trong bộ đệm / số weight thật: mỗi dòng bộ đệm có 24 ô (4 cluster × 3 hàng PE × 2 weight), ảnh
rộng thì 4 cluster chia nhau theo không gian và nhận **cùng** weight (×4), ảnh 8×8 thì 2 nhóm filter (×2), 4×4 và
2×2 thì mỗi cluster một nhóm filter (×1).

### Nguyên nhân

1. **Bộ đệm weight chứa cả lớp (11 conv).** Pha `GET_WGHT` nạp *mọi* bộ weight của lớp (số lượt weight × số lô
   channel, ví dụ 8 × 128 = 1.024 bộ ở 512 → 512) vào bộ đệm 8.192 dòng **trước** khi tính, rồi mỗi lượt đọc lại bộ
   của nó. Dung lượng 8.192 × 24 = 196.608 ô, chia cho hệ số nhân bản: lớp conv dùng được tối đa khoảng 49 k weight ở
   ảnh ≥ 16 (×4), 98 k ở 8×8, 196 k ở 4×4. VGG16 cần tới 2,36 M (gấp 12 lần bộ đệm ở 512 → 512). Tăng
   `BUFFER_WIDTH_WGHT` lên 17 bit (131 k dòng × 288 bit ≈ 37,7 Mb) vượt toàn bộ BRAM + URAM của ZU7EV (≈ 38 Mb, đang
   dùng 188 BRAM + 10 URAM), nên không phải lối ra.
2. **Trường địa chỉ iact 13 bit (#37, 3 conv).** 32×32×64 ghi 13.056 từ / lượt, 4×4×512 ghi 9.216, trường giữ tối đa
   8.191.
3. **Pooling ảnh rộng ≤ 4 (#27, 2 pooling).** Kết quả ghi lại vào bộ đệm iact sai (lỗi RTL đã đo 2026-11-07).
4. Phụ: `QUANT_AMOUNT` 512 (bảng bias / lượng tử 512 mục, dựng RTL khác với bản MNIST 64).

Thời gian mô phỏng **không** phải vấn đề: ước ≈ 10,4 M chu kỳ (1,0), 11,8 M (1,1); Verilator chạy khoảng 16–33 k chu
kỳ / s (`2026-11-30_verilator.md`: 32.725 chu kỳ trong 1–2 s), tức khoảng 5–12 phút mô phỏng mỗi ảnh mỗi chế độ, cộng
phần Python sinh luồng và kết quả tham chiếu (MNIST 5,6 M MAC mất khoảng 15 s, tuyến tính thì VGG16 khoảng 15 phút).

### Muốn chạy VGG16-CIFAR thật thì phải làm gì

| Cách | Thay đổi | Đánh giá |
|---|---|---|
| A. Nạp weight theo lượt (stream) | RTL: `GET_WGHT` chuyển vào vòng tính, bộ đệm chỉ giữ 2 bộ (bộ đang tính + bộ kế), nạp bộ kế trong lúc PE tính (W1 prefetch đã đề xuất 2026-11-29) | **Tốt nhất**: bỏ hẳn giới hạn #29 cho mọi model, đồng thời giấu `load_wght` sau tính (−8..−37 % đã ước). Việc lớn ở FSM chính và thứ tự luồng Python |
| B. Bỏ nhân bản weight theo cluster | RTL: lưu mỗi bộ 1 lần, phát cho các cluster theo bộ định tuyến | Giảm 2–4 lần dòng bộ đệm và từ DMA, nhưng riêng nó chưa đủ (512 → 512 vẫn 98 k dòng) |
| C. Chia lớp ở phía host | Python: tách filter thành nhóm vừa bộ đệm, chia ảnh 32×32×64 theo hàng, gửi kết quả ra DRAM rồi ghép | Không sửa RTL nhưng không còn là chạy trọn trên chip, nhiều lượt DRAM, testbench chưa hỗ trợ lớp giữa gửi ra ngoài |
| D. Tăng `BUFFER_WIDTH_WGHT` | Tham số | Không đủ bộ nhớ trên ZU7EV |

Cộng thêm: sửa #27 (pooling ảnh hẹp) và nới trường iact lên 14 bit (#37), dựng với `QUANT_AMOUNT` 512.

## Model thay thế (đủ sâu, chạy được ngay)

Tất cả qua **mọi** kiểm tra ở cả 3 chế độ, cùng bản dựng MNIST (`QUANT_AMOUNT` 64):

| Model | Lớp (conv) | MAC | Weight | Dòng bộ đệm lớn nhất | Ước chu kỳ (1,1) / (1,0) | Ghi chú |
|---|---:|---:|---:|---:|---:|---|
| plain-20 (ResNet-20 CIFAR bỏ nhánh tắt, conv stride 2) | 20 (19) | 47,8 M | 0,31 M | 3.072 | 1,41 M / 1,35 M | Cấu trúc chuẩn của ResNet-CIFAR, 16/32/64 filter |
| plain-20, max pool thay stride 2 | 22 (19) | 40,7 M | 0,31 M | 3.072 | 1,22 M / 1,16 M | Tránh conv stride 2 |
| plain-32 | 32 (31) | 76,1 M | 0,50 M | 3.072 | 2,25 M / 2,15 M | |
| **plain-56** | 56 (55) | 132,8 M | 0,89 M | 3.072 | 3,94 M / 3,76 M | **Sâu nhất**, khoảng 2–4 phút Verilator |
| VGG16 hẹp (13 conv 32–64 filter, 3 pooling) | 17 (13) | 35,4 M | 0,41 M | 6.144 | 1,08 M / 1,02 M | Giữ độ sâu VGG16 |
| VGG8 hẹp (6 conv 32–64, 3 pooling) | 10 (6) | 29,5 M | 0,15 M | 6.144 | 0,86 M / 0,83 M | Nhỏ, kiểm nhanh |

Không qua (giữ để so): VGG11-CIFAR 9/14 lớp bị chặn (#29 ×7, #37, #27 ×2), VGG16 nửa kênh (32–256) 10/19 (#29 ×8,
#27 ×2), VGG16 bỏ 2 pooling cuối 13/17 (#29 ×11, #37 ×6, Dense 4×4×512 = 8.192 đầu vào vượt 8.136 của #50).

Lưu ý:

- **Conv stride 2 phải đệm đối xứng** như PyTorch (`padding=1`, ONNX `pads [1,1,1,1]`). TensorFlow `"same"` đệm
  `[0,0,1,1]` trên ảnh chẵn và bị chặn (#42). Script đặt `padding_pads` như `onnx2model`; khi dựng model thật thì xuất
  từ PyTorch qua ONNX.
- **Nhánh tắt (residual add)** không có trong OpenEye (upstream `c342d04` DAG chưa lấy), nên ResNet thật phải chạy
  dạng "plain"; muốn có residual thì cộng ở host hoặc thêm phép cộng vào RTL.
- Global average pooling không có: thay bằng Dense trên 8×8×64 = 4.096 đầu vào (dưới giới hạn 8.136 của #50).
- Qua kiểm tra của toolchain chưa có nghĩa là đúng trên RTL: bước 2 là chạy thật bằng Verilator (thêm model vào
  `data_create.create_layer`, chạy 3 chế độ, so với tham chiếu).

## File

- `2026-12-05_vgg16_capacity/capacity.py`: dựng model, chạy kiểm tra, ghi `capacity.json` và `capacity.txt` (từng lớp).
- `2026-12-05_vgg16_capacity/summary.py` → `summary.txt` (mỗi model mỗi chế độ: số lớp bị chặn, lý do, MAC, ước chu kỳ).
