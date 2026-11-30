#!/bin/bash
# mk_all.sh <tree>: the Makefile-flow cases of the 2026-11-29 review, one after the other (shared sim_build).
R=$(dirname "$0"); T=$1
$R/mkv.sh $T cpc_default                                     # Makefile default: Conv_Pool_Conv 16x2x4 -> 16
$R/mkv.sh $T concat LAYER=Concat_Block                       # new in 3096593
$R/mkv.sh $T conv8x8 LAYER=Convolution_Single INPUT_SIZE_X=8 INPUT_SIZE_Y=8 INPUT_CHANNELS=4 NUM_FILTERS=16
$R/mkv.sh $T fc LAYER=FC OUTPUT_SIZE=10
$R/mkv.sh $T conv8x8_sparse LAYER=Convolution_Single INPUT_SIZE_X=8 INPUT_SIZE_Y=8 INPUT_CHANNELS=4 NUM_FILTERS=16 \
    SPARSITY_EN=1 PARALLEL_MACS=2
$R/mkv.sh $T conv8x8_cc2 LAYER=Convolution_Single INPUT_SIZE_X=8 INPUT_SIZE_Y=8 INPUT_CHANNELS=4 NUM_FILTERS=16 \
    CLUSTER_ROWS=2 CLUSTER_COLUMNS=2 PARALLEL_MACS=2
# added after the first six: separate cluster count from PARALLEL_MACS, and sparse with zeros in the data
$R/mkv.sh $T conv8x8_cc2_pm1 LAYER=Convolution_Single INPUT_SIZE_X=8 INPUT_SIZE_Y=8 INPUT_CHANNELS=4 NUM_FILTERS=16 \
    CLUSTER_ROWS=2 CLUSTER_COLUMNS=2
$R/mkv.sh $T conv8x8_sparse_zeros LAYER=Convolution_Single INPUT_SIZE_X=8 INPUT_SIZE_Y=8 INPUT_CHANNELS=4 NUM_FILTERS=16 \
    SPARSITY_EN=1 PARALLEL_MACS=2 USE_SPARSE_IACTS=1 USE_SPARSE_WEIGHTS=1
