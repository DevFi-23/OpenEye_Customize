#!/bin/bash
# Hardware int8 accuracy and sparsity of every variant of make_variants.sh (and the base checkpoint):
# doc/experiments/2026-12-08_vgg16_narrow/eval_int8.py on the 10,000 CIFAR-10 test images, image 0 checked against
# the testbench reference. Waits for each checkpoint; skips variants already evaluated. From the repository root:
#   bash doc/experiments/2026-12-10_sparsity_sweep/eval_variants.sh [names...]
# Output: <this dir>/eval/<name>.json, summary lines in <this dir>/eval_log.txt.
cd "$(dirname "$0")/../../.."
D=doc/experiments/2026-12-10_sparsity_sweep
V=doc/demo_notebooks/vgg16_narrow_sparsity
export OMP_NUM_THREADS=${OMP_NUM_THREADS:-4} OPENBLAS_NUM_THREADS=${OPENBLAS_NUM_THREADS:-4} TF_CPP_MIN_LOG_LEVEL=3
NAMES=${*:-"base w30_os w50_os w70_os w80_os w90_os w95_os a60_os a70_os a80_os a85_os a90_os w30_ft w50_ft w70_ft w80_ft w90_ft w95_ft a60_ft a70_ft a80_ft a85_ft a90_ft w70a70_ft w70a85_ft w90a70_ft w90a85_ft"}
for n in $NAMES; do
  ck=$V/$n.pth; [ $n = base ] && ck=doc/demo_notebooks/cifar10_vgg16_narrow_model.pth
  [ -f $D/eval/$n.json ] && continue
  while ! grep -q "saved $ck " $D/variants_log.txt 2>/dev/null && [ $n != base ]; do sleep 30; done
  start=$(date +%s)
  venv/bin/python doc/experiments/2026-12-08_vgg16_narrow/eval_int8.py $ck 10000 --check 1 --json $D/eval/$n.json \
    > $D/eval/$n.txt 2>&1
  echo "$n: $(grep -E 'accuracy on|weights 0|numpy model|Error' $D/eval/$n.txt | tr '\n' ' ') ($(( $(date +%s) - start )) s)" >> $D/eval_log.txt
done
echo "== done" >> $D/eval_log.txt
