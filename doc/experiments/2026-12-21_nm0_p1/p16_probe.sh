#!/bin/bash
# N:M0 P1.6 (plan doc/experiments/2026-12-17_nm0_proposal/plan.md): one compute pass of layer L3 (conv 32 -> 64 channels,
# 16 x 16, 512 passes; the "L3" of the estimate 205 -> 135 / 113, report section 7.2), measured with the busy-flag probe
# of doc/experiments/2026-12-10_fsm_overlap (run_probe.py: Icarus, test image 0, OPENEYE_LAYER_ONLY=3, the layers
# before it in Python), for base (flag off), nm50_ft and nm25_sr (flag off and on). All five at once (one tag each).
# From the repository root:
#   bash doc/experiments/2026-12-21_nm0_p1/p16_probe.sh
# Output: <this dir>/p16_probe/<name>_<flag>.json (the probe's overlap.json), result lines in
# <this dir>/p16_probe_log.txt; then p16_compare.py (cycle tables + the passes of L3) into p16_compare.txt.
cd "$(dirname "$0")/../../.."
D=doc/experiments/2026-12-21_nm0_p1
F=doc/experiments/2026-12-10_fsm_overlap
O=$D/p16_probe
mkdir -p $O
export PATH=$PWD/venv/bin:$PATH
unset OPENEYE_WGHT_BLOCK OPENEYE_WGHT_ZERO_FRACTION OPENEYE_LAYER_ONLY OPENEYE_RUN_TAG OPENEYE_SIM OPENEYE_MEM
one() {   # name checkpoint flag
  local tag=p16_$1_$3 start=$(date +%s) flag="OPENEYE_WGHT_BLOCK=dense"   # unset until 2026-12-23, when longest became the default
  [ $3 = on ] && flag="OPENEYE_WGHT_BLOCK=longest"
  r=$(env $flag timeout 10800 python $F/run_probe.py $tag $2 0 3 2>&1 | grep RESULT)
  cp test/.temp/probe_overlap_$tag/overlap.json $O/$1_$3.json 2>/dev/null
  blocks=$(grep -hoE "layer [0-9]+: weight block [0-9]+ of [0-9]+ words" test/.temp/probe_overlap_$tag/cocotb_sim.log 2>/dev/null | tr '\n' ' ')
  echo "$1 $3: $r ($(( $(date +%s) - start )) s) ${blocks:-no block line}" >> $D/p16_probe_log.txt
}
N=doc/demo_notebooks/vgg16_narrow_nm0
one base doc/demo_notebooks/cifar10_vgg16_narrow_model.pth off &
one nm50_ft $N/nm50_ft.pth off &
one nm50_ft $N/nm50_ft.pth on &
one nm25_sr $N/nm25_sr.pth off &
one nm25_sr $N/nm25_sr.pth on &
wait
python $D/p16_compare.py > $D/p16_compare.txt 2>&1
echo "done" >> $D/p16_probe_log.txt
