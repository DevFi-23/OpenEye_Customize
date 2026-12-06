#!/bin/bash
# mk_new.sh <tree>: upstream 1df5577 through its own Makefile flow (2026-11-29_upstream_0c5c303_review/mkv.sh, same
# buffer depths). First the 8 cases of the 2026-11-29 review (mk_all.sh), then cases aimed at 68f1e77 / c5af7b1
# (cluster mapping of wide images, "Fixed Scaling Issues"): their test_single_layers default (28 x 4 x 2 -> 16, 1 cluster),
# the same on CR 2 x CC 2, and a VGG-like 32 x 8 x 4 -> 16 on CR 2 x CC 2. From the repository root.
R=doc/experiments/2026-11-29_upstream_0c5c303_review; T=$1
$R/mk_all.sh $T
$R/mkv.sh $T conv28x4 LAYER=Convolution_Single INPUT_SIZE_X=28 INPUT_SIZE_Y=4 INPUT_CHANNELS=2 NUM_FILTERS=16
$R/mkv.sh $T conv28x4_cc2 LAYER=Convolution_Single INPUT_SIZE_X=28 INPUT_SIZE_Y=4 INPUT_CHANNELS=2 NUM_FILTERS=16 \
    CLUSTER_ROWS=2 CLUSTER_COLUMNS=2
$R/mkv.sh $T conv32x8_cc2 LAYER=Convolution_Single INPUT_SIZE_X=32 INPUT_SIZE_Y=8 INPUT_CHANNELS=4 NUM_FILTERS=16 \
    CLUSTER_ROWS=2 CLUSTER_COLUMNS=2
