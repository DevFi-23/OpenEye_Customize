# Bug #58: layer pooling hạ ready nhưng vẫn đếm word lượng tử (2026-12-11)

Mở, chưa sửa (sửa cần đổi RTL, chờ đồng ý). Chỉ đọc RTL và chạy test có sẵn.

## Cách layer pooling chạy (MaxPool 2 × 2)

Luồng DMA của một layer pooling: 14 word cấu hình + 1 word mặt nạ PE (trạng thái 1), 3 word router (2), rồi
`QUANT_TRANS_CYCLES` word lượng tử (6); không có iact, weight, bias. FSM chính: 1 → 2 → 6 → 12 ⇄ 13 (14 giữa các lượt)
→ 1. Không dùng PE, bộ chuyển iact, FSM psum.

- Trạng thái 6 (GET_QUANTIZE) với pooling: mở đọc mọi ô bộ đệm iact, hạ `ready_dma_o`, chờ đủ `QUANT_TRANS_CYCLES`
  chu kỳ có `enable_dma_i_reg` rồi sang 12.
- Một lượt = 2 hàng input × 4 kênh → 1 hàng output × 4 kênh:
  - 12 MAXPOOLING_READ: mỗi chu kỳ đọc 1 word 64 bit = 2 pixel cạnh nhau × 4 kênh, lấy max ngang (`pooling_stage_2`),
    so với bộ đệm vòng (`ring_buffer_pipelined`, một hàng output): hàng trên ghi max ngang, hàng dưới gộp thành max 2 × 2.
    W + 1 chu kỳ (W = rộng input).
  - 13 MAXPOOLING_SEND: đẩy W/2 pixel output (4 kênh = 32 bit mỗi chu kỳ) vào thanh ghi dịch, ghi một hàng bộ đệm
    iact mỗi 8 lần đẩy. W/2 chu kỳ.
  - 14 MAXPOOLING_WAIT: 3 chu kỳ khôi phục địa chỉ đọc, quay lại 12.
- Số chu kỳ = (H/2) × (C/4) × (1,5·W + 4), khớp đúng profile VGG16-narrow (ảnh 0, (1,1)):

| Layer | Input | Lượt | Chu kỳ/lượt | Tính | Đo (pooling) |
|---|---|---|---|---|---|
| L2 | 32×32×32 | 16 × 8 = 128 | 33 + 16 + 3 | 6.656 | 6.656 |
| L5 | 16×16×64 | 8 × 16 = 128 | 17 + 8 + 3 | 3.584 | 3.584 |
| L9 | 8×8×64 | 4 × 16 = 64 | 9 + 4 + 3 | 1.024 | 1.024 |

(phase pooling gộp 12 + 13 + 14; lượt cuối không có 14: 3 chu kỳ đọc thêm ở lượt đầu bù lại.) Mỗi layer pooling còn
21 chu kỳ cấu hình + 40 chu kỳ lượng tử; cả ba layer 11.447 chu kỳ = 1,2 % của 934.170.

## 40 word lượng tử của pooling

- `LayerMapper` của toolchain luôn thêm phần lượng tử (`write_quant_and_offset`) cho mọi loại layer; pooling không có
  hệ số lượng tử nên cả 40 word đều 0 (luồng VGG16-narrow layer 2: word 19–58 đều 0).
- RTL đi qua trạng thái 6 và chỉ sang 12 sau `QUANT_TRANS_CYCLES` chu kỳ có valid (40 ở bản dựng 64 filter, 640 ở bản
  dựng `QUANT_AMOUNT = 1024` của `test_pooling.py`). Các word không được dùng.

## Lỗi

Trong GET_QUANTIZE, với pooling, `ready_dma_o <= 0` (sau chu kỳ đầu) nhưng bộ đếm `fsm_cycle` tăng theo
`enable_dma_i_reg` (valid) chứ không theo word được nhận (valid & ready). Với DMA tôn trọng ready (AXI-Stream: AXI DMA
trên board, `fpga/sw/openeye_test.c` gửi trọn luồng từng layer bằng `XAxiDma_SimpleTransfer`; driver mô hình bộ nhớ
`OPENEYE_MEM`), hầu hết word lượng tử của pooling không được nhận; FSM vẫn đếm đủ, làm pooling, về trạng thái 1, và
layer sau nhận các word 0 còn lại làm cấu hình của nó. Driver mặc định của testbench đẩy mỗi chu kỳ một word và bỏ qua
ready, nên các word thừa rơi mất và lỗi bị che.

Tái hiện (khoảng 3 phút mỗi lần, Icarus):

```
venv/bin/python -m pytest -q "test/cocotb_fpga/test_pooling.py::test_conv_maxpool_conv[2-8]"                  # PASS
OPENEYE_MEM=ideal venv/bin/python -m pytest -q "test/cocotb_fpga/test_pooling.py::test_conv_maxpool_conv[2-8]" # FAIL
```

Log (trích, `2026-12-11_pooling_quant_ready/fail_mem_ideal_log.txt`): layer pooling vào 6 lúc 11.220 ns, sang 12 lúc
17.620 ns (640 chu kỳ = `QUANT_TRANS_CYCLES`), về 1 lúc 17.820 ns; transfer 658 word (15 + 3 + 640) của pooling chỉ xong
lúc 24.220 ns = 17.820 + 640 chu kỳ, tức layer Conv sau đã nhận các word 0 đó; nó đọc `trans_cycles_iact = 0`,
`trans_cycles_psum = 0`, đứng ở trạng thái 3 với ready cao 5.000 chu kỳ, `Error found in Iact storage`.

Hệ quả: trên board, mọi model có pooling ở giữa (MNIST, VGG16-narrow) hỏng từ layer ngay sau pooling. Mọi kết quả RTL
trước đây dùng driver mặc định, không bị ảnh hưởng.

## Đề xuất sửa (chờ đồng ý)

- R1 (1 dòng RTL, khuyên dùng): bỏ `ready_dma_o <= 0` của nhánh pooling trong GET_QUANTIZE (giữ phần mở đọc bộ đệm
  iact); 40 word được nhận vào `quant_reg` và bỏ đi như hiện nay. Luồng DMA không đổi.
- R2: pooling đi thẳng 2 → 12 và toolchain không gửi phần lượng tử cho pooling (tiết kiệm 40 chu kỳ mỗi layer pooling,
  120 ở VGG16-narrow); đổi cả RTL lẫn toolchain.
- Kiểm: hai lệnh trên PASS cả hai; thêm ca `OPENEYE_MEM=ideal` vào `test_pooling.py`; hồi quy đầy đủ.
