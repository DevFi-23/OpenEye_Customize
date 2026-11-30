
## 16x3_f4_q32_dma64
Convolution_Single 16x3x4 k3x3 f4 | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 32 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 18 | 18 | 0 | 18 | 18 | 0 | 0 -> 0 |  |
| load_iact | 24 | 24 | 0 | 24 | 24 | 0 | 0 -> 0 | 100% -> 100% |
| load_wght | 120 | 120 | 0 | 120 | 120 | 0 | 0 -> 0 | 15% -> 15% |
| load_bias | 2 | 2 | 0 | 2 | 2 | 0 | 0 -> 0 | 75% -> 75% |
| load_quant | 20 | 20 | 0 | 20 | 20 | 0 | 0 -> 0 | 12% -> 12% |
| convert_iact | 251 | 251 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 357 | 357 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 98 | 98 | 0 | 96 | 96 | 0 | 0 -> 0 | 75% -> 75% |
| **TOTAL** | 890 | 890 | 0 | 280 | 280 | 0 | 0 -> 0 |  |

## Summary

| case | cycles base | cycles new | change | DMA words base | DMA words new | change |
|---|---:|---:|---:|---:|---:|---:|
| 16x3_f4_q32_dma64 | 890 | 890 | 0 | 280 | 280 | 0 |
| 32x3_f16_q32_dma64 | 2795 | (not run) | | | | |
| 32x3_f4_q32_dma32 | 1856 | (not run) | | | | |
| 32x3_f4_q32_dma64 | 1482 | (not run) | | | | |
| 8x1_f4_q1024_dma64 | 1158 | (not run) | | | | |
| 8x1_f4_q32_dma64 | 538 | (not run) | | | | |
| mnist1_28x28_c4_f32_q32_dma64 | 40616 | (not run) | | | | |
| mnist2_14x14_c32_f32_q32_dma64 | 61736 | (not run) | | | | |
| mnist3_8x8_c32_f32_q32_dma64 | 19512 | (not run) | | | | |
| model_mnist16_c2 | 40546 | (not run) | | | | |
| model_mnist_real_c1 | 217313 | (not run) | | | | |
| model_mnist_real_c2 | 220494 | (not run) | | | | |
