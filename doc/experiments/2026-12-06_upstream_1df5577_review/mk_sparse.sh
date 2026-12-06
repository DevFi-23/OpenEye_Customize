#!/bin/bash
# mk_sparse.sh <tree>: sparse with zeros in the data, on 1 cluster (the 2026-11-29 default, PASS there) and on CR 2 x CC 2
# (the 1df5577 default, FAIL in mk_new.sh), to tell a regression from a multi-cluster sparse fault. Run with SIM=verilator.
R=doc/experiments/2026-11-29_upstream_0c5c303_review; T=$1
$R/mkv.sh $T sparse_zeros_cc1 LAYER=Convolution_Single INPUT_SIZE_X=8 INPUT_SIZE_Y=8 INPUT_CHANNELS=4 NUM_FILTERS=16 \
    SPARSITY_EN=1 PARALLEL_MACS=2 USE_SPARSE_IACTS=1 USE_SPARSE_WEIGHTS=1 CLUSTER_ROWS=1 CLUSTER_COLUMNS=1
$R/mkv.sh $T sparse_zeros_cc1_pm1 LAYER=Convolution_Single INPUT_SIZE_X=8 INPUT_SIZE_Y=8 INPUT_CHANNELS=4 NUM_FILTERS=16 \
    SPARSITY_EN=1 PARALLEL_MACS=1 USE_SPARSE_IACTS=1 USE_SPARSE_WEIGHTS=1 CLUSTER_ROWS=1 CLUSTER_COLUMNS=1
$R/mkv.sh $T sparse_zeros_iact_only LAYER=Convolution_Single INPUT_SIZE_X=8 INPUT_SIZE_Y=8 INPUT_CHANNELS=4 NUM_FILTERS=16 \
    SPARSITY_EN=1 PARALLEL_MACS=2 USE_SPARSE_IACTS=1 USE_SPARSE_WEIGHTS=0
