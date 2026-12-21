#!/bin/bash
# P0.5 (plan doc/experiments/2026-12-17_nm0_proposal/plan.md): int8 accuracy of the N:M0 variants of make_variants.sh as
# the OpenEye hardware computes it, doc/experiments/2026-12-08_vgg16_narrow/eval_int8.py on the 10,000 CIFAR-10 test
# images, image 0 checked against the testbench reference (as eval_base.sh did for base / w50_ft / w70_ft / w80_ft).
# Every checkpoint builds in its own directory (test/.temp/eval_int8_<name>/), so JOBS of them (default 4, 3 threads
# each; about 7 GB of memory is enough) run at once. Skips names already evaluated. From the repository root:
#   bash doc/experiments/2026-12-19_nm0_p0/eval_variants.sh [names...]
# Output: <this dir>/eval/<name>.json and .log, one summary line per name in <this dir>/eval_variants_log.txt.
cd "$(dirname "$0")/../../.."
D=doc/experiments/2026-12-19_nm0_p0
V=doc/demo_notebooks/vgg16_narrow_nm0
E=doc/experiments/2026-12-08_vgg16_narrow/eval_int8.py
JOBS=${JOBS:-4}
export OMP_NUM_THREADS=${OMP_NUM_THREADS:-3} OPENBLAS_NUM_THREADS=${OPENBLAS_NUM_THREADS:-3} TF_CPP_MIN_LOG_LEVEL=3
NAMES=${*:-"nm50_ft nm25_sr nm25_g nm25_ft nm50_os nm25_os nm50_sub4_ft c24_ft nm25_ft12"}
mkdir -p $D/eval
run() {   # name
  local n=$1 start=$SECONDS
  venv/bin/python $E $V/$n.pth 10000 --check 1 --json $D/eval/$n.json > $D/eval/$n.log 2>&1
  echo "$n: $(grep -E 'accuracy on|weights 0|numpy model|Error' $D/eval/$n.log | tr '\n' ' ') ($((SECONDS - start)) s)" \
    >> $D/eval_variants_log.txt
}
echo "== start ($(date '+%F %T'), $JOBS at once)" >> $D/eval_variants_log.txt
for n in $NAMES; do
  [ -f $D/eval/$n.json ] && { echo "$n: exists" >> $D/eval_variants_log.txt; continue; }
  [ -f $V/$n.pth ] || { echo "$n: no checkpoint $V/$n.pth" >> $D/eval_variants_log.txt; continue; }
  while [ "$(jobs -rp | wc -l)" -ge "$JOBS" ]; do wait -n; done
  run $n &
done
wait
echo "== done ($(date '+%F %T'))" >> $D/eval_variants_log.txt
