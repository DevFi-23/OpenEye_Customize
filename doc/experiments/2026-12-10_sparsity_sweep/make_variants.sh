#!/bin/bash
# Sparse variants of the trained VGG16-narrow (models/train_cifar.py --init ... --prune / --act-sparsity), one process
# each, sequential (6 CPU threads). One-shot (--epochs 0) and fine-tuned (--epochs 3 --lr 0.01). From the repository root:
#   bash doc/experiments/2026-12-10_sparsity_sweep/make_variants.sh
# Checkpoints: doc/demo_notebooks/vgg16_narrow_sparsity/<name>.pth (ignored by git); log: <this dir>/variants_log.txt.
cd "$(dirname "$0")/../../.."
BASE=doc/demo_notebooks/cifar10_vgg16_narrow_model.pth
OUT=doc/demo_notebooks/vgg16_narrow_sparsity
LOG=doc/experiments/2026-12-10_sparsity_sweep/variants_log.txt
export TF_CPP_MIN_LOG_LEVEL=3
mkdir -p $OUT
one() {   # name, then the options
  name=$1; shift
  if [ -f $OUT/$name.pth ]; then echo "$name: exists" >> $LOG; return; fi
  echo "== $name: $*" >> $LOG
  venv/bin/python models/train_cifar.py --init $BASE --out $OUT/$name.pth "$@" 2>&1 \
    | grep -E "^vgg16_narrow|^saved|Error|Traceback" >> $LOG
}
for w in 30 50 70 80 90 95; do one w${w}_os --prune 0.$w --epochs 0; done
for a in 60 70 80 85 90; do one a${a}_os --act-sparsity 0.$a --epochs 0; done
for w in 30 50 70 80 90 95; do one w${w}_ft --prune 0.$w --epochs 3 --lr 0.01; done
for a in 60 70 80 85 90; do one a${a}_ft --act-sparsity 0.$a --epochs 3 --lr 0.01; done
for w in 70 90; do for a in 70 85; do one w${w}a${a}_ft --prune 0.$w --act-sparsity 0.$a --epochs 3 --lr 0.01; done; done
echo "== done" >> $LOG
