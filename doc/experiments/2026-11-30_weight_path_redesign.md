# Đường weight: lãng phí nằm ở đâu, và thiết kế lại thay cho P1-A (2026-11-30)

Tài liệu này chỉ chứa phép đo và đề xuất: **tôi không sửa RTL hay Python của dự án**. Nó thay cho mục 3 (P1-A) của `2026-11-29_p1_design.md`.

- Đúng như bạn nhận xét: P1-A ("gửi 8 bit, giãn thành ô 12 bit overhead 0") chỉ sửa ở cửa vào DMA. Bên trong vẫn giữ nguyên định dạng 12 bit: bộ đệm URAM, làn bus, SPad của PE, bộ giải mã.
- Ba phép đo hôm nay cho thấy định dạng 12 bit chỉ là phần nhỏ của lãng phí.

Các file của thí nghiệm nằm ở `2026-11-30_wght_send/`:
- `probe_wsend.py`, `run_wsend.py`: probe theo dõi việc nạp weight vào PE;
- `stream_dup.py`: giải mã luồng DMA weight thành từng làn;
- kết quả: `stream_dup.txt`, `wsend_conv*.json`, `profile_conv*.json`.

Mọi phép đo chạy trên RTL dev `52b110f` nguyên trạng, CR 2 X 4 Y 3 (nếu không ghi khác), dữ liệu ngẫu nhiên với seed 1, input không có số 0.

## 1. Ba chỗ lãng phí, đo được

### 1.1 Luồng DMA chở weight lặp lại cho từng cluster (lớn nhất)

Mỗi hàng của bộ đệm có một làn 24 bit cho mỗi cặp (cluster, hàng PE). Các cluster dùng chung filter vẫn nhận mỗi cluster một bản sao riêng trên DMA. `stream_dup.py` giải mã phần weight của luồng DMA thật:

| Layer (chạy riêng) | Cấu hình | Số làn | Làn khác nhau | Bit DMA / (số weight × 12 bit) |
|---|---|---:|---:|---:|
| Conv 14×14×16 → 32 | CR 1 Y 3 | 6 | 3 | 2,67 |
| | CR 2 Y 3 | 12 | 3 (làn 0 = 3 = 6 = 9, …) | 4,44 |
| | CR 4 Y 3 | 24 | 6 | 4,00 |
| | CR 8 Y 3 | 48 | 12 | 4,00 |
| | CR 2 Y 4 X 2 | 16 | 4 | 5,33 |
| | CR 8 Y 4 X 2 | 64 | 7 | **10,67** |
| Conv 7×7×32 → 32 | CR 1 / 2 / 4 / 8 Y 3 | 6 / 12 / 24 / 48 | 3 / 6 / 12 / 24 | 2,67 / 2,22 / 2,00 / 2,00 |
| Conv 28×28×1 → 16 | CR 2 / CR 8 Y 3 | 12 / 48 | 3 / 6 | 4,44 / 8,00 |
| MNIST đã huấn luyện, cả mạng (profile 26/11) | CR 2 Y 3 | 12 | (2–4 bản mỗi layer) | **3,58 lần lượng weight 8 bit** |

- Luồng weight dài gấp **2,0–10,7 lần** lượng weight thật ở 12 bit, và gấp **3–16 lần** nếu tính theo weight 8 bit.
- Định dạng 12 bit chỉ đóng góp hệ số 1,5 trong đó; hệ số còn lại đến từ bản sao cho từng cluster và word đệm.
- Điều này cũng giải thích vì sao tỉ trọng `load_wght` tăng theo CR: 8,4 % ở CR 1, 40 % ở CR 8. Cluster càng nhiều thì càng nhiều bản sao.
- P1-A chỉ bỏ được hệ số 1,5.

### 1.2 Nạp lại weight vào PE ở mỗi lượt: PE đứng chờ hoàn toàn

`probe_wsend.py` theo dõi trạng thái tính (`current_state_computing`) của cả 48 PE ở mọi chu kỳ:

| Layer | Pha tính toán (probe) | Số lượt | Mỗi lượt: gửi weight / gửi iact / cả lượt | Chu kỳ gửi weight | PE ở trạng thái CALC trong lúc gửi weight |
|---|---:|---:|---|---:|---:|
| Conv 14×14×16 → 32 | 26.064 | 112 | 98 / 73 / ~200 | 10.976 (**42 %**) | **0 %** (77 % IDLE, 16 % SEND_PSUM, 6 % chờ) |
| Conv 7×7×32 → 32 | 11.917 | 56 | 98 / 73 / ~196 | 5.488 (**46 %**) | **0 %** |
| Conv 28×28×1 → 16 | 11.999 | 1 | — | 26 | — |

- Ở mỗi lượt, bộ đệm URAM gửi lại 96 hàng weight vào PE. PE chỉ bắt đầu tính khi đã có đủ cả weight lẫn iact của lượt đó.
- Ở Conv 14×14×16 → 32, phần nạp lại này (10.976 chu kỳ) lớn gấp 2,9 lần cả pha nạp DMA (`load_wght` 3.840).
- **Phần gửi iact (73 chu kỳ) chạy song song và cũng làm PE đứng chờ.** Vì vậy chỉ bỏ phần gửi weight thì mỗi lượt chỉ ngắn đi 98 − 73 = 25 chu kỳ. Muốn lấy được cả 98 chu kỳ thì iact cũng phải nạp chồng được với lúc tính.
- Với input có nhiều số 0 (sau ReLU), phần tính ngắn lại, nên tỉ trọng phần nạp lại còn lớn hơn.

### 1.3 Bên trong PE

- SPad weight có 192 word × 24 bit = 4.608 bit (RTL `WGHT_DATA_WORDS` = 192; Python lấp tới 96 word = 192 weight), mỗi word gồm 2 ô {overhead 4, giá trị 8}. (Đính chính 30/11: bản đầu ghi nhầm 96 word = 2.304 bit.) Weight thật có 95–99,7 % số khác 0, nên 4 bit overhead gần như không bao giờ có ích. Bỏ qua weight 0 chỉ lợi 0–26 chu kỳ mỗi mạng MNIST (bước 2 ngày 18/11).
- Ngoài ra còn SPad địa chỉ weight (đếm ô theo cột) và logic giải mã overhead (`data_pipeline_wght.v`). Hai thứ này cũng là nguồn của #22, #47, #48 và lý do PE không làm được `PARALLEL_MACS` khác 2.
- Theo báo cáo Vivado 22/11, mỗi PE có **1 RAMB18E2 (18 kbit)**, chỉ chứa SPad dữ liệu weight. Theo `report_ram_utilization` trên checkpoint đã route (`2026-11-30_pe_b_checks/ram_pe_excerpt.txt`), bộ nhớ là 256 × 24, dùng 6.144 / 18.432 bit (33 %), và **chiếm cả hai cổng** (A 256 × 18 + B 256 × 6). Vì vậy còn dung lượng bit nhưng không còn cổng rảnh; với weight 8 bit (word 16 bit, một cổng) thì cổng B được giải phóng.

## 2. Thiết kế lại (thay P1-A), ba bậc

| Bậc | Đổi gì | Lợi | Chi phí, rủi ro |
|---|---|---|---|
| **1. Định dạng DMA tối ưu** (chỉ top) | DMA chỉ chở các làn khác nhau, weight 8 bit, gói liền thành luồng bit (hàng không phải thẳng biên word). `GET_WGHT` thành bộ giải gói, với ánh xạ "cluster → cluster nguồn" theo layer (≤ 16 × 4 bit regmap) để nhân bản làn. Python tìm làn trùng (như `stream_dup.py`) và đóng gói. | Bit weight trên DMA giảm **67–94 %** so với hiện nay (P1-A: 33 %). MNIST: `load_wght` 38.880 → khoảng 10.900 chu kỳ, **khoảng −14 %** cả mạng (P1-A: −7,9 %). Lợi lớn nhất ở CR 4–8, nơi `load_wght` chiếm 28–40 %. | Chỉ ở top: barrel shifter + bộ chọn làn, khoảng vài trăm LUT (CR 2) tới vài nghìn LUT (CR 8), cần Vivado xác nhận. PE không đổi. Nếu làm riêng bậc này thì vẫn phải nhân bản và giãn ra 12 bit trước bộ đệm; bậc 2 sẽ bỏ phần đó. |
| **2. Weight 8 bit gốc trong PE, nạp một lần mỗi layer** | Bỏ CSC weight trong PE: SPad 8 bit, bỏ SPad địa chỉ weight, địa chỉ cột tính bằng chỉ số lượt × số word mỗi cột (như FSM dense đang làm). `data_pipeline_wght` chỉ còn bộ đếm ghi. RAMB18 sẵn có giữ **toàn bộ phần weight của PE cho cả layer** thay vì một lượt, nên không còn nạp lại 112 lần. SPad weight chuyển từ 1 cổng sang 2 cổng (vẫn 1 RAMB18). Đi kèm: **SPad iact đệm đôi** (16 × 12 bit, nhỏ) để nạp iact của lượt sau trong lúc tính lượt này. | Mỗi layer conv: chỉ phần weight thì **−8,0 … −8,6 %** (iact còn chặn), có cả iact đệm đôi thì **−31 … −34 %** (Conv 14×14×16 → 32 và 7×7×32 → 32: mỗi lượt từ ~200 xuống ~102 chu kỳ). Bộ đệm URAM chỉ còn cho layer quá lớn. Mở đường cho `PARALLEL_MACS` 4: weight dense nên 4 weight / word là việc tự nhiên. | Viết lại phần weight của FSM sparse trong PE và đường iact vào PE: lớn nhất, phải kiểm lại toàn bộ. Dung lượng: Conv 14×14×16 → 32 / 7×7×32 → 32 ở CR 2 cần 1.536 weight mỗi PE (12,3 kbit, vừa RAMB18). Các layer lớn của MNIST cần 6.144 (49 kbit): phải dùng 3 RAMB18 mỗi PE (+48 RAMB36, tổng 236 / 312) hoặc giữ cách nạp mỗi lượt cho layer đó. Mất khả năng bỏ qua weight 0 (đo được gần 0). Model cần prune thì nên prune có cấu trúc (bớt filter / channel). |
| **3. Nạp trước (W1)** | Weight của layer sau được nạp vào nửa còn lại của bộ nhớ weight (trong PE hoặc URAM) trong lúc layer trước tính. Cần bộ nạp riêng, chia DMA, `skipWght` thật (`2026-11-29_p1_design.md` mục 4). | Che phần DMA còn lại sau bậc 1 (MNIST khoảng 10.900 chu kỳ còn trên đường găng) | Như mục 4 của tài liệu 29/11 |

Cách dùng bảng này:
- Bậc 1 nhắm vào DRAM / băng thông, đúng mục tiêu của dự án. Nó độc lập với PE và kiểm được khớp từng bit so với hiện nay.
- Bậc 2 nhắm vào thời gian tính và là chỗ lợi lớn nhất, nhưng chỉ đạt hết khi làm cùng SPad iact đệm đôi.
- Bậc 3 gỡ phần nạp còn lại khỏi đường găng.

## 3. Thứ tự đề xuất

1. **Bậc 1** trước: chỉ ở top, rủi ro thấp, lợi băng thông ngay. Thí nghiệm trước bằng Python, không sửa RTL: đếm số bit DMA của luồng gói lại cho MNIST và mạng Bảng 2 ở 16 cấu hình (mở rộng `stream_dup.py`), để có con số thay cho ước lượng "khoảng −14 %".
2. **Bậc 2**: trước khi sửa RTL, làm hai việc:
   - mô hình chu kỳ theo lượt (gửi weight / gửi iact / tính) từ probe, chạy trên MNIST và Bảng 2;
   - kiểm dung lượng RAMB18 theo từng layer.
3. **Bậc 3** sau cùng.

P1-A không cần làm riêng nữa: phần đổi 8 bit của nó nằm trong bậc 1.

Mọi bước sửa RTL vẫn cần bạn đồng ý.
