#!/bin/bash
# probe_overlap.py on representative layers of the trained VGG16-narrow, one isolated layer per run (run_probe.py,
# Icarus, test image 0). Several workers can run at once (atomic mkdir lock per layer). From the repository root:
#   bash doc/experiments/2026-12-10_fsm_overlap/probe_layers.sh [layers...]
# Output: <this dir>/runs/L<n>.json (the probe's overlap.json), log lines in <this dir>/probe_log.txt.
cd "$(dirname "$0")/../../.."
D=doc/experiments/2026-12-10_fsm_overlap
for n in ${*:-16 2 7 0 3 11}; do
  [ -f $D/runs/L$n.json ] && continue
  mkdir $D/runs/.lock_L$n 2>/dev/null || continue
  start=$(date +%s)
  r=$(timeout 10800 venv/bin/python $D/run_probe.py L$n doc/demo_notebooks/cifar10_vgg16_narrow_model.pth 0 $n 2>&1 \
      | grep RESULT)
  cp test/.temp/probe_overlap_L$n/overlap.json $D/runs/L$n.json 2>/dev/null
  echo "L$n: $r ($(( $(date +%s) - start )) s)" >> $D/probe_log.txt
done
