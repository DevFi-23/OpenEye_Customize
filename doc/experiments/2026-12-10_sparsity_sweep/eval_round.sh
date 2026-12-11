#!/bin/bash
# The same evaluation as eval_variants.sh with the ReLU layers requantized to nearest (eval_int8.py --round-relu,
# act_round), for the main variants. From the repository root:
#   bash doc/experiments/2026-12-10_sparsity_sweep/eval_round.sh [names...]
# Output: <this dir>/eval_round/<name>.json, summary lines in <this dir>/eval_round_log.txt.
cd "$(dirname "$0")/../../.."
D=doc/experiments/2026-12-10_sparsity_sweep
V=doc/demo_notebooks/vgg16_narrow_sparsity
export OMP_NUM_THREADS=${OMP_NUM_THREADS:-4} OPENBLAS_NUM_THREADS=${OPENBLAS_NUM_THREADS:-4} TF_CPP_MIN_LOG_LEVEL=3
NAMES=${*:-"base a60_os a60_ft a70_ft a80_ft a85_ft a90_ft w70_ft w90_ft w95_ft w70a70_ft w90a85_ft"}
for n in $NAMES; do
  ck=$V/$n.pth; [ $n = base ] && ck=doc/demo_notebooks/cifar10_vgg16_narrow_model.pth
  [ -f $D/eval_round/$n.json ] && continue
  mkdir $D/eval_round/.lock_$n 2>/dev/null || continue
  while ! grep -q "saved $ck " $D/variants_log.txt 2>/dev/null && [ $n != base ]; do sleep 30; done
  start=$(date +%s)
  venv/bin/python doc/experiments/2026-12-08_vgg16_narrow/eval_int8.py $ck 10000 --check 1 --round-relu \
    --json $D/eval_round/$n.json > $D/eval_round/$n.txt 2>&1
  echo "$n: $(grep -E 'accuracy on|numpy model|Error' $D/eval_round/$n.txt | tr '\n' ' ') ($(( $(date +%s) - start )) s)" >> $D/eval_round_log.txt
done
