#!/bin/bash
# mk_e2e.sh <tree>: the multi-layer cases again with ISOLATED_LAYER_TRIALS=0. Upstream's Makefile (1df5577) exports
# ISOLATED_LAYER_TRIALS=1: every layer is reset and fed its reference input, so a multi-layer PASS of mk_new.sh does not
# cover the on-chip hand-over between layers (psums -> iact buffer). Here the whole model runs as one program, as in the
# 2026-11-29 review and in every dev test. Run with SIM=verilator. From the repository root.
R=doc/experiments/2026-11-29_upstream_0c5c303_review; T=$1
$R/mkv.sh $T e2e_cpc ISOLATED_LAYER_TRIALS=0
$R/mkv.sh $T e2e_fc LAYER=FC OUTPUT_SIZE=10 ISOLATED_LAYER_TRIALS=0
$R/mkv.sh $T e2e_stack LAYER=Convolution_Stack INPUT_SIZE_X=8 INPUT_SIZE_Y=8 INPUT_CHANNELS=4 NUM_FILTERS=16 \
    ISOLATED_LAYER_TRIALS=0
$R/mkv.sh $T e2e_concat LAYER=Concat_Block ISOLATED_LAYER_TRIALS=0
$R/mkv.sh $T e2e_cpc_sparse_zeros SPARSITY_EN=1 PARALLEL_MACS=2 USE_SPARSE_IACTS=1 USE_SPARSE_WEIGHTS=1 \
    ISOLATED_LAYER_TRIALS=0
