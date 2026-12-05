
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
| compute | 357 | 373 | +16 (+4.5%) | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 98 | 98 | 0 | 96 | 96 | 0 | 0 -> 0 | 75% -> 75% |
| **TOTAL** | 890 | 906 | +16 (+1.8%) | 280 | 280 | 0 | 0 -> 0 |  |

## 32x3_f16_q32_dma64
Convolution_Single 32x3x4 k3x3 f16 | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 32 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 18 | 18 | 0 | 18 | 18 | 0 | 0 -> 0 |  |
| load_iact | 48 | 48 | 0 | 48 | 48 | 0 | 0 -> 0 | 100% -> 100% |
| load_wght | 480 | 480 | 0 | 480 | 480 | 0 | 0 -> 0 | 15% -> 15% |
| load_bias | 8 | 8 | 0 | 8 | 8 | 0 | 0 -> 0 | 75% -> 75% |
| load_quant | 20 | 20 | 0 | 20 | 20 | 0 | 0 -> 0 | 50% -> 50% |
| convert_iact | 411 | 411 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 1040 | 1167 | +127 (+12.2%) | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 770 | 770 | 0 | 768 | 768 | 0 | 0 -> 0 | 75% -> 75% |
| **TOTAL** | 2795 | 2922 | +127 (+4.5%) | 1342 | 1342 | 0 | 0 -> 0 |  |

## 32x3_f4_q32_dma32
Convolution_Single 32x3x4 k3x3 f4 | 2x2 clusters, DMA 32 b, psum 20 b, QUANT_AMOUNT 32 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 34 | 34 | 0 | 34 | 34 | 0 | 0 -> 0 |  |
| load_iact | 96 | 96 | 0 | 96 | 96 | 0 | 0 -> 0 | 100% -> 100% |
| load_wght | 216 | 216 | 0 | 216 | 216 | 0 | 0 -> 0 | 17% -> 17% |
| load_bias | 4 | 4 | 0 | 4 | 4 | 0 | 0 -> 0 | 75% -> 75% |
| load_quant | 40 | 40 | 0 | 40 | 40 | 0 | 0 -> 0 | 12% -> 12% |
| convert_iact | 411 | 411 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 669 | 700 | +31 (+4.6%) | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 386 | 386 | 0 | 384 | 384 | 0 | 0 -> 0 | 75% -> 75% |
| **TOTAL** | 1856 | 1887 | +31 (+1.7%) | 774 | 774 | 0 | 0 -> 0 |  |

## 32x3_f4_q32_dma64
Convolution_Single 32x3x4 k3x3 f4 | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 32 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 18 | 18 | 0 | 18 | 18 | 0 | 0 -> 0 |  |
| load_iact | 48 | 48 | 0 | 48 | 48 | 0 | 0 -> 0 | 100% -> 100% |
| load_wght | 120 | 120 | 0 | 120 | 120 | 0 | 0 -> 0 | 15% -> 15% |
| load_bias | 2 | 2 | 0 | 2 | 2 | 0 | 0 -> 0 | 75% -> 75% |
| load_quant | 20 | 20 | 0 | 20 | 20 | 0 | 0 -> 0 | 12% -> 12% |
| convert_iact | 411 | 411 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 669 | 700 | +31 (+4.6%) | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 194 | 194 | 0 | 192 | 192 | 0 | 0 -> 0 | 75% -> 75% |
| **TOTAL** | 1482 | 1513 | +31 (+2.1%) | 400 | 400 | 0 | 0 -> 0 |  |

## 8x1_f4_q1024_dma64
Convolution_Single 8x1x4 k3x3 f4 | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 1024 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 18 | 18 | 0 | 18 | 18 | 0 | 0 -> 0 |  |
| load_iact | 4 | 4 | 0 | 4 | 4 | 0 | 0 -> 0 | 100% -> 100% |
| load_wght | 120 | 120 | 0 | 120 | 120 | 0 | 0 -> 0 | 15% -> 15% |
| load_bias | 2 | 2 | 0 | 2 | 2 | 0 | 0 -> 0 | 75% -> 75% |
| load_quant | 640 | 640 | 0 | 640 | 640 | 0 | 0 -> 0 | 0% -> 0% |
| convert_iact | 179 | 179 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 161 | 161 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 34 | 34 | 0 | 32 | 32 | 0 | 0 -> 0 | 38% -> 38% |
| **TOTAL** | 1158 | 1158 | 0 | 816 | 816 | 0 | 0 -> 0 |  |

## 8x1_f4_q32_dma64
Convolution_Single 8x1x4 k3x3 f4 | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 32 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 18 | 18 | 0 | 18 | 18 | 0 | 0 -> 0 |  |
| load_iact | 4 | 4 | 0 | 4 | 4 | 0 | 0 -> 0 | 100% -> 100% |
| load_wght | 120 | 120 | 0 | 120 | 120 | 0 | 0 -> 0 | 15% -> 15% |
| load_bias | 2 | 2 | 0 | 2 | 2 | 0 | 0 -> 0 | 75% -> 75% |
| load_quant | 20 | 20 | 0 | 20 | 20 | 0 | 0 -> 0 | 12% -> 12% |
| convert_iact | 179 | 179 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 161 | 161 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 34 | 34 | 0 | 32 | 32 | 0 | 0 -> 0 | 38% -> 38% |
| **TOTAL** | 538 | 538 | 0 | 196 | 196 | 0 | 0 -> 0 |  |

## mnist1_28x28_c4_f32_q32_dma64
Convolution_Single 28x28x4 k3x3 f32 | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 32 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 18 | 18 | 0 | 18 | 18 | 0 | 0 -> 0 |  |
| load_iact | 392 | 392 | 0 | 392 | 392 | 0 | 0 -> 0 | 100% -> 100% |
| load_wght | 960 | 960 | 0 | 960 | 960 | 0 | 0 -> 0 | 15% -> 15% |
| load_bias | 16 | 16 | 0 | 16 | 16 | 0 | 0 -> 0 | 75% -> 75% |
| load_quant | 20 | 20 | 0 | 20 | 20 | 0 | 0 -> 0 | 100% -> 100% |
| convert_iact | 2111 | 2111 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 22761 | 23017 | +256 (+1.1%) | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 14338 | 14338 | 0 | 14336 | 14336 | 0 | 0 -> 0 | 66% -> 66% |
| **TOTAL** | 40616 | 40872 | +256 (+0.6%) | 15742 | 15742 | 0 | 0 -> 0 |  |

## mnist2_14x14_c32_f32_q32_dma64
Convolution_Single 14x14x32 k3x3 f32 | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 32 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 18 | 18 | 0 | 18 | 18 | 0 | 0 -> 0 |  |
| load_iact | 784 | 784 | 0 | 784 | 784 | 0 | 0 -> 0 | 100% -> 100% |
| load_wght | 7680 | 7680 | 0 | 7680 | 7680 | 0 | 0 -> 0 | 15% -> 15% |
| load_bias | 16 | 16 | 0 | 16 | 16 | 0 | 0 -> 0 | 75% -> 75% |
| load_quant | 20 | 20 | 0 | 20 | 20 | 0 | 0 -> 0 | 100% -> 100% |
| convert_iact | 4679 | 4679 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 44953 | 45977 | +1024 (+2.3%) | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 3586 | 3586 | 0 | 3584 | 3584 | 0 | 0 -> 0 | 66% -> 66% |
| **TOTAL** | 61736 | 62760 | +1024 (+1.7%) | 12102 | 12102 | 0 | 0 -> 0 |  |

## mnist3_8x8_c32_f32_q32_dma64
Convolution_Single 8x8x32 k3x3 f32 | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 32 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 18 | 18 | 0 | 18 | 18 | 0 | 0 -> 0 |  |
| load_iact | 256 | 256 | 0 | 256 | 256 | 0 | 0 -> 0 | 100% -> 100% |
| load_wght | 3840 | 3840 | 0 | 3840 | 3840 | 0 | 0 -> 0 | 30% -> 30% |
| load_bias | 16 | 16 | 0 | 16 | 16 | 0 | 0 -> 0 | 75% -> 75% |
| load_quant | 20 | 20 | 0 | 20 | 20 | 0 | 0 -> 0 | 100% -> 100% |
| convert_iact | 1671 | 1671 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 12665 | 13177 | +512 (+4.0%) | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 1026 | 1026 | 0 | 1024 | 1024 | 0 | 0 -> 0 | 75% -> 75% |
| **TOTAL** | 19512 | 20024 | +512 (+2.6%) | 5174 | 5174 | 0 | 0 -> 0 |  |

## model_mnist16_c2
MNIST (6 layers) | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 32 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 123 | 123 | 0 | 108 | 108 | 0 | 10 -> 10 |  |
| load_iact | 196 | 196 | 0 | 196 | 196 | 0 | 0 -> 0 |  |
| load_wght | 5100 | 5100 | 0 | 5100 | 5100 | 0 | 0 -> 0 |  |
| load_bias | 36 | 36 | 0 | 36 | 36 | 0 | 0 -> 0 |  |
| load_quant | 120 | 120 | 0 | 80 | 80 | 0 | 0 -> 0 |  |
| convert_iact | 4724 | 4724 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 21993 | 22437 | +444 (+2.0%) | 0 | 0 | 0 | 0 -> 0 |  |
| writeback | 4960 | 4960 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| pooling | 3280 | 3280 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 14 | 14 | 0 | 12 | 12 | 0 | 0 -> 0 |  |
| **TOTAL** | 40546 | 40990 | +444 (+1.1%) | 5532 | 5532 | 0 | 10 -> 10 |  |

| # | layer | cycles base | cycles new | change | DMA words base | DMA words new | change |
|---:|---|---:|---:|---:|---:|---:|---:|
| 0 | Conv 28x28x2->16 k3x3 | 11322 | 11386 | +64 (+0.6%) | 482 | 482 | 0 |
| 1 | Pool 28x28x16 | 2617 | 2617 | 0 | 18 | 18 | 0 |
| 2 | Conv 14x14x16->16 k3x3 | 16522 | 16776 | +254 (+1.5%) | 1966 | 1966 | 0 |
| 3 | Pool 14x14x16 | 745 | 745 | 0 | 18 | 18 | 0 |
| 4 | Conv 7x7x16->16 k3x3 | 5690 | 5815 | +125 (+2.2%) | 1006 | 1006 | 0 |
| 5 | Dense 784->10 | 3650 | 3651 | +1 (+0.0%) | 2042 | 2042 | 0 |

## model_mnist_real_c1
MNIST_REAL (6 layers) | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 64 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 123 | 123 | 0 | 108 | 108 | 0 | 10 -> 10 |  |
| load_iact | 100 | 100 | 0 | 100 | 100 | 0 | 0 -> 0 |  |
| load_wght | 38880 | 38880 | 0 | 38880 | 38880 | 0 | 0 -> 0 |  |
| load_bias | 92 | 92 | 0 | 92 | 92 | 0 | 0 -> 0 |  |
| load_quant | 240 | 240 | 0 | 160 | 160 | 0 | 0 -> 0 |  |
| convert_iact | 10376 | 10376 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 146722 | 151096 | +4374 (+3.0%) | 0 | 0 | 0 | 0 -> 0 |  |
| writeback | 12814 | 12814 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| pooling | 7952 | 7952 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 14 | 14 | 0 | 12 | 12 | 0 | 0 -> 0 |  |
| **TOTAL** | 217313 | 221687 | +4374 (+2.0%) | 39352 | 39352 | 0 | 10 -> 10 |  |

| # | layer | cycles base | cycles new | change | DMA words base | DMA words new | change |
|---:|---|---:|---:|---:|---:|---:|---:|
| 0 | Conv 28x28x1->32 k3x3 | 19189 | 19245 | +56 (+0.3%) | 414 | 414 | 0 |
| 1 | Pool 28x28x32 | 5213 | 5213 | 0 | 18 | 18 | 0 |
| 2 | Conv 14x14x32->64 k3x3 | 113223 | 115248 | +2025 (+1.8%) | 15450 | 15450 | 0 |
| 3 | Pool 14x14x64 | 2861 | 2861 | 0 | 18 | 18 | 0 |
| 4 | Conv 7x7x64->64 k3x3 | 62830 | 65087 | +2257 (+3.6%) | 15450 | 15450 | 0 |
| 5 | Dense 3136->10 | 13997 | 14033 | +36 (+0.3%) | 8002 | 8002 | 0 |

## model_mnist_real_c2
MNIST_REAL (6 layers) | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 64 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 123 | 123 | 0 | 108 | 108 | 0 | 10 -> 10 |  |
| load_iact | 196 | 196 | 0 | 196 | 196 | 0 | 0 -> 0 |  |
| load_wght | 39120 | 39120 | 0 | 39120 | 39120 | 0 | 0 -> 0 |  |
| load_bias | 92 | 92 | 0 | 92 | 92 | 0 | 0 -> 0 |  |
| load_quant | 240 | 240 | 0 | 160 | 160 | 0 | 0 -> 0 |  |
| convert_iact | 10376 | 10376 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 149567 | 153779 | +4212 (+2.8%) | 0 | 0 | 0 | 0 -> 0 |  |
| writeback | 12814 | 12814 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| pooling | 7952 | 7952 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 14 | 14 | 0 | 12 | 12 | 0 | 0 -> 0 |  |
| **TOTAL** | 220494 | 224706 | +4212 (+1.9%) | 39688 | 39688 | 0 | 10 -> 10 |  |

| # | layer | cycles base | cycles new | change | DMA words base | DMA words new | change |
|---:|---|---:|---:|---:|---:|---:|---:|
| 0 | Conv 28x28x2->32 k3x3 | 22136 | 22264 | +128 (+0.6%) | 750 | 750 | 0 |
| 1 | Pool 28x28x32 | 5213 | 5213 | 0 | 18 | 18 | 0 |
| 2 | Conv 14x14x32->64 k3x3 | 113223 | 115248 | +2025 (+1.8%) | 15450 | 15450 | 0 |
| 3 | Pool 14x14x64 | 2861 | 2861 | 0 | 18 | 18 | 0 |
| 4 | Conv 7x7x64->64 k3x3 | 63045 | 65087 | +2042 (+3.2%) | 15450 | 15450 | 0 |
| 5 | Dense 3136->10 | 14016 | 14033 | +17 (+0.1%) | 8002 | 8002 | 0 |

## Summary

| case | cycles base | cycles new | change | DMA words base | DMA words new | change |
|---|---:|---:|---:|---:|---:|---:|
| 16x3_f4_q32_dma64 | 890 | 906 | +16 (+1.8%) | 280 | 280 | 0 |
| 32x3_f16_q32_dma64 | 2795 | 2922 | +127 (+4.5%) | 1342 | 1342 | 0 |
| 32x3_f4_q32_dma32 | 1856 | 1887 | +31 (+1.7%) | 774 | 774 | 0 |
| 32x3_f4_q32_dma64 | 1482 | 1513 | +31 (+2.1%) | 400 | 400 | 0 |
| 8x1_f4_q1024_dma64 | 1158 | 1158 | 0 | 816 | 816 | 0 |
| 8x1_f4_q32_dma64 | 538 | 538 | 0 | 196 | 196 | 0 |
| mnist1_28x28_c4_f32_q32_dma64 | 40616 | 40872 | +256 (+0.6%) | 15742 | 15742 | 0 |
| mnist2_14x14_c32_f32_q32_dma64 | 61736 | 62760 | +1024 (+1.7%) | 12102 | 12102 | 0 |
| mnist3_8x8_c32_f32_q32_dma64 | 19512 | 20024 | +512 (+2.6%) | 5174 | 5174 | 0 |
| model_mnist16_c2 | 40546 | 40990 | +444 (+1.1%) | 5532 | 5532 | 0 |
| model_mnist_real_c1 | 217313 | 221687 | +4374 (+2.0%) | 39352 | 39352 | 0 |
| model_mnist_real_c2 | 220494 | 224706 | +4212 (+1.9%) | 39688 | 39688 | 0 |
