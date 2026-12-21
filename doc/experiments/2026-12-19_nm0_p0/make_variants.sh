#!/bin/bash
# N:M0 variants of the trained VGG16-narrow (plan doc/experiments/2026-12-17_nm0_proposal/plan.md, step P0.4):
# models/train_cifar.py --nm0 on conv 1-12 (conv 0 and the Dense layer dense), geometry of the base build
# (geometry_base.json, P0.1). One process each, sequential, as doc/experiments/2026-12-10_sparsity_sweep/make_variants.sh.
# From the repository root:
#   bash doc/experiments/2026-12-19_nm0_p0/make_variants.sh
# Checkpoints: doc/demo_notebooks/vgg16_narrow_nm0/<name>.pth (ignored by git); log: <this dir>/variants_log.txt
# (an existing checkpoint is skipped: delete it to make it again).
#   nm50_os, nm25_os   projection only (--epochs 0), for P1
#   nm50_ft            50 %, fixed mask, 3 epochs, lr 0.01 (the recipe of w50_ft)
#   nm25_ft            25 %, the same recipe
#   nm25_g             25 % from nm50_ft (two steps 50 -> 25)
#   nm25_sr            25 %, SR-STE 10 epochs lr 0.02, then 2 epochs with the fixed mask
#   nm25_ft12          P0.7 side test: 25 %, fixed mask, 12 epochs lr 0.02 (nm25_sr's schedule), never replaces nm25_sr
#   controls (accuracy only, P0.5 does not run them on the hardware):
#   nm50_sub4_ft       50 % in blocks of 4 filters of the column (2 of every 4, the last kept: 2:4 along the filters)
#   c24_ft             2:4 along the input channels (NVIDIA's pattern, not the column rule)
cd "$(dirname "$0")/../../.."
BASE=doc/demo_notebooks/cifar10_vgg16_narrow_model.pth
GEOMETRY=doc/experiments/2026-12-19_nm0_p0/geometry_base.json
OUT=doc/demo_notebooks/vgg16_narrow_nm0
LOG=doc/experiments/2026-12-19_nm0_p0/variants_log.txt
export TF_CPP_MIN_LOG_LEVEL=3
mkdir -p $OUT
one() {   # name, init checkpoint, then the options
  name=$1; init=$2; shift 2
  if [ -f $OUT/$name.pth ]; then echo "$name: exists" >> $LOG; return; fi
  echo "== $name: --init $init $* ($(date '+%F %T'))" >> $LOG
  start=$SECONDS
  venv/bin/python models/train_cifar.py --init $init --nm0-geometry $GEOMETRY --out $OUT/$name.pth "$@" 2>&1 \
    | grep -E "^vgg16_narrow|^saved|Error|Traceback" >> $LOG
  echo "   $name: $((SECONDS - start)) s" >> $LOG
}
one nm50_os $BASE --nm0 0.5 --epochs 0
one nm25_os $BASE --nm0 0.25 --epochs 0
one nm50_ft $BASE --nm0 0.5 --epochs 3 --lr 0.01
one nm25_ft $BASE --nm0 0.25 --epochs 3 --lr 0.01
one nm25_g $OUT/nm50_ft.pth --nm0 0.25 --epochs 3 --lr 0.01
one nm25_sr $BASE --nm0 0.25 --nm0-method srste --epochs 10 --lr 0.02
one nm50_sub4_ft $BASE --nm0 0.5 --nm0-sub 4 --epochs 3 --lr 0.01
one c24_ft $BASE --nm0 0.5 --nm0-group channel --epochs 3 --lr 0.01
one nm25_ft12 $BASE --nm0 0.25 --epochs 12 --lr 0.02        # P0.7 (2026-12-21): nm25_sr's epochs and lr, fixed mask
echo "== done ($(date '+%F %T'))" >> $LOG
