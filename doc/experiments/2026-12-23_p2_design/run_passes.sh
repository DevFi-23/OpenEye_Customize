#!/bin/bash
# Pass timing of every conv / dense layer of VGG16-narrow for the P2 design (plan doc/experiments/2026-12-17_nm0_proposal/
# plan.md section 8): nm50_ft and nm25_sr (both levels, owner's decision of 2026-12-23); test image 0, mode
# (1,1), default weight block (option C), Icarus, one layer per process, 7 at a time. No RTL, source or test change.
#   bash doc/experiments/2026-12-23_p2_design/run_passes.sh [layers...]
cd "$(dirname "$0")/../../.."
D=doc/experiments/2026-12-23_p2_design
O=$D/passes
mkdir -p $O
export PATH=$PWD/venv/bin:$PATH
unset OPENEYE_WGHT_BLOCK OPENEYE_WGHT_ZERO_FRACTION OPENEYE_LAYER_ONLY OPENEYE_RUN_TAG OPENEYE_SIM OPENEYE_MEM
one() {   # name checkpoint layer
  local tag=$1_L$3 start=$(date +%s)
  r=$(timeout 14400 python $D/run_passes.py $tag $2 0 $3 2>&1 | grep RESULT)
  cp test/.temp/p2_passes_$tag/passes.json $O/$tag.json 2>/dev/null
  echo "$r ($(( $(date +%s) - start )) s)" >> $D/passes_log.txt
}
export -f one; export D O
N=doc/demo_notebooks/vgg16_narrow_nm0
LAYERS=${*:-"1 4 3 6 7 8 0 16 10 11 12 13 14 15"}
for l in $LAYERS; do echo nm50_ft $N/nm50_ft.pth $l; echo nm25_sr $N/nm25_sr.pth $l; done | xargs -P 7 -L 1 bash -c 'one "$@"' _
echo "done" >> $D/passes_log.txt
