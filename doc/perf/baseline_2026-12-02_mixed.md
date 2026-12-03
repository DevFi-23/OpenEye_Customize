
## 16x3_f4_q32_dma64
Convolution_Single 16x3x4 k3x3 f4 | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 32 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 18 | 18 | 0 | 18 | 18 | 0 | 0 -> 0 |  |
| load_iact | 24 | 24 | 0 | 24 | 24 | 0 | 0 -> 0 | 100% -> 100% |
| load_wght | 120 | 72 | -48 (-40.0%) | 120 | 72 | -48 (-40.0%) | 0 -> 0 | 15% -> 25% |
| load_bias | 2 | 2 | 0 | 2 | 2 | 0 | 0 -> 0 | 75% -> 75% |
| load_quant | 20 | 20 | 0 | 20 | 20 | 0 | 0 -> 0 | 12% -> 12% |
| convert_iact | 251 | 251 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 357 | 356 | -1 (-0.3%) | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 98 | 98 | 0 | 96 | 96 | 0 | 0 -> 0 | 75% -> 75% |
| **TOTAL** | 890 | 841 | -49 (-5.5%) | 280 | 232 | -48 (-17.1%) | 0 -> 0 |  |

## 32x3_f16_q32_dma64
Convolution_Single 32x3x4 k3x3 f16 | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 32 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 18 | 18 | 0 | 18 | 18 | 0 | 0 -> 0 |  |
| load_iact | 48 | 48 | 0 | 48 | 48 | 0 | 0 -> 0 | 100% -> 100% |
| load_wght | 480 | 288 | -192 (-40.0%) | 480 | 288 | -192 (-40.0%) | 0 -> 0 | 15% -> 25% |
| load_bias | 8 | 8 | 0 | 8 | 8 | 0 | 0 -> 0 | 75% -> 75% |
| load_quant | 20 | 20 | 0 | 20 | 20 | 0 | 0 -> 0 | 50% -> 50% |
| convert_iact | 411 | 411 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 1040 | 1038 | -2 (-0.2%) | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 770 | 770 | 0 | 768 | 768 | 0 | 0 -> 0 | 75% -> 75% |
| **TOTAL** | 2795 | 2601 | -194 (-6.9%) | 1342 | 1150 | -192 (-14.3%) | 0 -> 0 |  |

## 32x3_f4_q32_dma32
Convolution_Single 32x3x4 k3x3 f4 | 2x2 clusters, DMA 32 b, psum 20 b, QUANT_AMOUNT 32 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 34 | 34 | 0 | 34 | 34 | 0 | 0 -> 0 |  |
| load_iact | 96 | 96 | 0 | 96 | 96 | 0 | 0 -> 0 | 100% -> 100% |
| load_wght | 216 | 144 | -72 (-33.3%) | 216 | 144 | -72 (-33.3%) | 0 -> 0 | 17% -> 25% |
| load_bias | 4 | 4 | 0 | 4 | 4 | 0 | 0 -> 0 | 75% -> 75% |
| load_quant | 40 | 40 | 0 | 40 | 40 | 0 | 0 -> 0 | 12% -> 12% |
| convert_iact | 411 | 411 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 669 | 667 | -2 (-0.3%) | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 386 | 386 | 0 | 384 | 384 | 0 | 0 -> 0 | 75% -> 75% |
| **TOTAL** | 1856 | 1782 | -74 (-4.0%) | 774 | 702 | -72 (-9.3%) | 0 -> 0 |  |

## 32x3_f4_q32_dma64
Convolution_Single 32x3x4 k3x3 f4 | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 32 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 18 | 18 | 0 | 18 | 18 | 0 | 0 -> 0 |  |
| load_iact | 48 | 48 | 0 | 48 | 48 | 0 | 0 -> 0 | 100% -> 100% |
| load_wght | 120 | 72 | -48 (-40.0%) | 120 | 72 | -48 (-40.0%) | 0 -> 0 | 15% -> 25% |
| load_bias | 2 | 2 | 0 | 2 | 2 | 0 | 0 -> 0 | 75% -> 75% |
| load_quant | 20 | 20 | 0 | 20 | 20 | 0 | 0 -> 0 | 12% -> 12% |
| convert_iact | 411 | 411 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 669 | 667 | -2 (-0.3%) | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 194 | 194 | 0 | 192 | 192 | 0 | 0 -> 0 | 75% -> 75% |
| **TOTAL** | 1482 | 1432 | -50 (-3.4%) | 400 | 352 | -48 (-12.0%) | 0 -> 0 |  |

## 8x1_f4_q1024_dma64
Convolution_Single 8x1x4 k3x3 f4 | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 1024 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 18 | 18 | 0 | 18 | 18 | 0 | 0 -> 0 |  |
| load_iact | 4 | 4 | 0 | 4 | 4 | 0 | 0 -> 0 | 100% -> 100% |
| load_wght | 120 | 72 | -48 (-40.0%) | 120 | 72 | -48 (-40.0%) | 0 -> 0 | 15% -> 25% |
| load_bias | 2 | 2 | 0 | 2 | 2 | 0 | 0 -> 0 | 75% -> 75% |
| load_quant | 640 | 640 | 0 | 640 | 640 | 0 | 0 -> 0 | 0% -> 0% |
| convert_iact | 179 | 179 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 161 | 161 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 34 | 34 | 0 | 32 | 32 | 0 | 0 -> 0 | 38% -> 38% |
| **TOTAL** | 1158 | 1110 | -48 (-4.1%) | 816 | 768 | -48 (-5.9%) | 0 -> 0 |  |

## 8x1_f4_q32_dma64
Convolution_Single 8x1x4 k3x3 f4 | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 32 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 18 | 18 | 0 | 18 | 18 | 0 | 0 -> 0 |  |
| load_iact | 4 | 4 | 0 | 4 | 4 | 0 | 0 -> 0 | 100% -> 100% |
| load_wght | 120 | 72 | -48 (-40.0%) | 120 | 72 | -48 (-40.0%) | 0 -> 0 | 15% -> 25% |
| load_bias | 2 | 2 | 0 | 2 | 2 | 0 | 0 -> 0 | 75% -> 75% |
| load_quant | 20 | 20 | 0 | 20 | 20 | 0 | 0 -> 0 | 12% -> 12% |
| convert_iact | 179 | 179 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 161 | 161 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 34 | 34 | 0 | 32 | 32 | 0 | 0 -> 0 | 38% -> 38% |
| **TOTAL** | 538 | 490 | -48 (-8.9%) | 196 | 148 | -48 (-24.5%) | 0 -> 0 |  |

## mnist1_28x28_c4_f32_q32_dma64
Convolution_Single 28x28x4 k3x3 f32 | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 32 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 18 | 18 | 0 | 18 | 18 | 0 | 0 -> 0 |  |
| load_iact | 392 | 392 | 0 | 392 | 392 | 0 | 0 -> 0 | 100% -> 100% |
| load_wght | 960 | 576 | -384 (-40.0%) | 960 | 576 | -384 (-40.0%) | 0 -> 0 | 15% -> 25% |
| load_bias | 16 | 16 | 0 | 16 | 16 | 0 | 0 -> 0 | 75% -> 75% |
| load_quant | 20 | 20 | 0 | 20 | 20 | 0 | 0 -> 0 | 100% -> 100% |
| convert_iact | 2111 | 2111 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 22761 | 22649 | -112 (-0.5%) | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 14338 | 14338 | 0 | 14336 | 14336 | 0 | 0 -> 0 | 66% -> 66% |
| **TOTAL** | 40616 | 40120 | -496 (-1.2%) | 15742 | 15358 | -384 (-2.4%) | 0 -> 0 |  |

## mnist2_14x14_c32_f32_q32_dma64
Convolution_Single 14x14x32 k3x3 f32 | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 32 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 18 | 18 | 0 | 18 | 18 | 0 | 0 -> 0 |  |
| load_iact | 784 | 784 | 0 | 784 | 784 | 0 | 0 -> 0 | 100% -> 100% |
| load_wght | 7680 | 4608 | -3072 (-40.0%) | 7680 | 4608 | -3072 (-40.0%) | 0 -> 0 | 15% -> 25% |
| load_bias | 16 | 16 | 0 | 16 | 16 | 0 | 0 -> 0 | 75% -> 75% |
| load_quant | 20 | 20 | 0 | 20 | 20 | 0 | 0 -> 0 | 100% -> 100% |
| convert_iact | 4679 | 4679 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 44953 | 44729 | -224 (-0.5%) | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 3586 | 3586 | 0 | 3584 | 3584 | 0 | 0 -> 0 | 66% -> 66% |
| **TOTAL** | 61736 | 58440 | -3296 (-5.3%) | 12102 | 9030 | -3072 (-25.4%) | 0 -> 0 |  |

## mnist3_8x8_c32_f32_q32_dma64
Convolution_Single 8x8x32 k3x3 f32 | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 32 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 18 | 18 | 0 | 18 | 18 | 0 | 0 -> 0 |  |
| load_iact | 256 | 256 | 0 | 256 | 256 | 0 | 0 -> 0 | 100% -> 100% |
| load_wght | 3840 | 2304 | -1536 (-40.0%) | 3840 | 2304 | -1536 (-40.0%) | 0 -> 0 | 30% -> 50% |
| load_bias | 16 | 16 | 0 | 16 | 16 | 0 | 0 -> 0 | 75% -> 75% |
| load_quant | 20 | 20 | 0 | 20 | 20 | 0 | 0 -> 0 | 100% -> 100% |
| convert_iact | 1671 | 1671 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 12665 | 12601 | -64 (-0.5%) | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 1026 | 1026 | 0 | 1024 | 1024 | 0 | 0 -> 0 | 75% -> 75% |
| **TOTAL** | 19512 | 17912 | -1600 (-8.2%) | 5174 | 3638 | -1536 (-29.7%) | 0 -> 0 |  |

## model_mnist16_c2
MNIST (6 layers) | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 32 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 123 | 123 | 0 | 108 | 108 | 0 | 10 -> 10 |  |
| load_iact | 196 | 196 | 0 | 196 | 196 | 0 | 0 -> 0 |  |
| load_wght | 5100 | 3060 | -2040 (-40.0%) | 5100 | 3060 | -2040 (-40.0%) | 0 -> 0 |  |
| load_bias | 36 | 36 | 0 | 36 | 36 | 0 | 0 -> 0 |  |
| load_quant | 120 | 120 | 0 | 80 | 80 | 0 | 0 -> 0 |  |
| convert_iact | 4724 | 4724 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 21993 | 21874 | -119 (-0.5%) | 0 | 0 | 0 | 0 -> 0 |  |
| writeback | 4960 | 4960 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| pooling | 3280 | 3280 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 14 | 14 | 0 | 12 | 12 | 0 | 0 -> 0 |  |
| **TOTAL** | 40546 | 38387 | -2159 (-5.3%) | 5532 | 3492 | -2040 (-36.9%) | 10 -> 10 |  |

| # | layer | cycles base | cycles new | change | DMA words base | DMA words new | change |
|---:|---|---:|---:|---:|---:|---:|---:|
| 0 | Conv 28x28x2->16 k3x3 | 11322 | 11170 | -152 (-1.3%) | 482 | 386 | -96 (-19.9%) |
| 1 | Pool 28x28x16 | 2617 | 2617 | 0 | 18 | 18 | 0 |
| 2 | Conv 14x14x16->16 k3x3 | 16522 | 15710 | -812 (-4.9%) | 1966 | 1198 | -768 (-39.1%) |
| 3 | Pool 14x14x16 | 745 | 745 | 0 | 18 | 18 | 0 |
| 4 | Conv 7x7x16->16 k3x3 | 5690 | 5298 | -392 (-6.9%) | 1006 | 622 | -384 (-38.2%) |
| 5 | Dense 784->10 | 3650 | 2847 | -803 (-22.0%) | 2042 | 1250 | -792 (-38.8%) |

## model_mnist_real_c1
MNIST_REAL (6 layers) | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 64 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 123 | 123 | 0 | 108 | 108 | 0 | 10 -> 10 |  |
| load_iact | 100 | 100 | 0 | 100 | 100 | 0 | 0 -> 0 |  |
| load_wght | 38880 | 23328 | -15552 (-40.0%) | 38880 | 23328 | -15552 (-40.0%) | 0 -> 0 |  |
| load_bias | 92 | 92 | 0 | 92 | 92 | 0 | 0 -> 0 |  |
| load_quant | 240 | 240 | 0 | 160 | 160 | 0 | 0 -> 0 |  |
| convert_iact | 10376 | 10376 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 146722 | 146406 | -316 (-0.2%) | 0 | 0 | 0 | 0 -> 0 |  |
| writeback | 12814 | 12814 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| pooling | 7952 | 7952 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 14 | 14 | 0 | 12 | 12 | 0 | 0 -> 0 |  |
| **TOTAL** | 217313 | 201445 | -15868 (-7.3%) | 39352 | 23800 | -15552 (-39.5%) | 10 -> 10 |  |

| # | layer | cycles base | cycles new | change | DMA words base | DMA words new | change |
|---:|---|---:|---:|---:|---:|---:|---:|
| 0 | Conv 28x28x1->32 k3x3 | 19189 | 18982 | -207 (-1.1%) | 414 | 318 | -96 (-23.2%) |
| 1 | Pool 28x28x32 | 5213 | 5213 | 0 | 18 | 18 | 0 |
| 2 | Conv 14x14x32->64 k3x3 | 113223 | 106986 | -6237 (-5.5%) | 15450 | 9306 | -6144 (-39.8%) |
| 3 | Pool 14x14x64 | 2861 | 2861 | 0 | 18 | 18 | 0 |
| 4 | Conv 7x7x64->64 k3x3 | 62830 | 56618 | -6212 (-9.9%) | 15450 | 9306 | -6144 (-39.8%) |
| 5 | Dense 3136->10 | 13997 | 10785 | -3212 (-22.9%) | 8002 | 4834 | -3168 (-39.6%) |

## model_mnist_real_c2
MNIST_REAL (6 layers) | 2x2 clusters, DMA 64 b, psum 20 b, QUANT_AMOUNT 64 | memory: ideal (legacy driver)

| phase | cycles base | cycles new | change | DMA words base | DMA words new | change | mem stall | bus eff. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| load_config | 123 | 123 | 0 | 108 | 108 | 0 | 10 -> 10 |  |
| load_iact | 196 | 196 | 0 | 196 | 196 | 0 | 0 -> 0 |  |
| load_wght | 39120 | 23472 | -15648 (-40.0%) | 39120 | 23472 | -15648 (-40.0%) | 0 -> 0 |  |
| load_bias | 92 | 92 | 0 | 92 | 92 | 0 | 0 -> 0 |  |
| load_quant | 240 | 240 | 0 | 160 | 160 | 0 | 0 -> 0 |  |
| convert_iact | 10376 | 10376 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| compute | 149567 | 149259 | -308 (-0.2%) | 0 | 0 | 0 | 0 -> 0 |  |
| writeback | 12814 | 12814 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| pooling | 7952 | 7952 | 0 | 0 | 0 | 0 | 0 -> 0 |  |
| readout | 14 | 14 | 0 | 12 | 12 | 0 | 0 -> 0 |  |
| **TOTAL** | 220494 | 204538 | -15956 (-7.2%) | 39688 | 24040 | -15648 (-39.4%) | 10 -> 10 |  |

| # | layer | cycles base | cycles new | change | DMA words base | DMA words new | change |
|---:|---|---:|---:|---:|---:|---:|---:|
| 0 | Conv 28x28x2->32 k3x3 | 22136 | 21832 | -304 (-1.4%) | 750 | 558 | -192 (-25.6%) |
| 1 | Pool 28x28x32 | 5213 | 5213 | 0 | 18 | 18 | 0 |
| 2 | Conv 14x14x32->64 k3x3 | 113223 | 106986 | -6237 (-5.5%) | 15450 | 9306 | -6144 (-39.8%) |
| 3 | Pool 14x14x64 | 2861 | 2861 | 0 | 18 | 18 | 0 |
| 4 | Conv 7x7x64->64 k3x3 | 63045 | 56842 | -6203 (-9.8%) | 15450 | 9306 | -6144 (-39.8%) |
| 5 | Dense 3136->10 | 14016 | 10804 | -3212 (-22.9%) | 8002 | 4834 | -3168 (-39.6%) |

## Summary

| case | cycles base | cycles new | change | DMA words base | DMA words new | change |
|---|---:|---:|---:|---:|---:|---:|
| 16x3_f4_q32_dma64 | 890 | 841 | -49 (-5.5%) | 280 | 232 | -48 (-17.1%) |
| 32x3_f16_q32_dma64 | 2795 | 2601 | -194 (-6.9%) | 1342 | 1150 | -192 (-14.3%) |
| 32x3_f4_q32_dma32 | 1856 | 1782 | -74 (-4.0%) | 774 | 702 | -72 (-9.3%) |
| 32x3_f4_q32_dma64 | 1482 | 1432 | -50 (-3.4%) | 400 | 352 | -48 (-12.0%) |
| 8x1_f4_q1024_dma64 | 1158 | 1110 | -48 (-4.1%) | 816 | 768 | -48 (-5.9%) |
| 8x1_f4_q32_dma64 | 538 | 490 | -48 (-8.9%) | 196 | 148 | -48 (-24.5%) |
| mnist1_28x28_c4_f32_q32_dma64 | 40616 | 40120 | -496 (-1.2%) | 15742 | 15358 | -384 (-2.4%) |
| mnist2_14x14_c32_f32_q32_dma64 | 61736 | 58440 | -3296 (-5.3%) | 12102 | 9030 | -3072 (-25.4%) |
| mnist3_8x8_c32_f32_q32_dma64 | 19512 | 17912 | -1600 (-8.2%) | 5174 | 3638 | -1536 (-29.7%) |
| model_mnist16_c2 | 40546 | 38387 | -2159 (-5.3%) | 5532 | 3492 | -2040 (-36.9%) |
| model_mnist_real_c1 | 217313 | 201445 | -15868 (-7.3%) | 39352 | 23800 | -15552 (-39.5%) |
| model_mnist_real_c2 | 220494 | 204538 | -15956 (-7.2%) | 39688 | 24040 | -15648 (-39.4%) |
