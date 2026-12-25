#!/bin/bash
# N:M0 P2 stage 1: every conv / dense layer of VGG16-narrow on its own on Icarus with PASS_OVERLAP = 1, through the pass
# probe of the design (../2026-12-23_p2_design/run_passes.py, observation only): bit-exact per layer, the pass timing
# for compare.py, and the RTL blocks' error messages (lines of the simulator's output). nm50_ft and nm25_sr, image 0,
# 7 at a time; base: layers 0, 3 and 8. From the repository root:
#   bash doc/experiments/2026-12-23_p2_pa1/run_passes.sh
cd "$(dirname "$0")/../../.."
D=doc/experiments/2026-12-23_p2_pa1
P=doc/experiments/2026-12-23_p2_design
O=$D/passes
mkdir -p $O
export PATH=$PWD/venv/bin:$PATH PASS_OVERLAP=1
unset OPENEYE_WGHT_BLOCK OPENEYE_WGHT_ZERO_FRACTION OPENEYE_LAYER_ONLY OPENEYE_RUN_TAG OPENEYE_SIM OPENEYE_MEM
one() {   # name checkpoint layer
  local tag=pa1_$1_L$3 start=$(date +%s) log
  log=test/.temp/$tag.log
  timeout 14400 python $P/run_passes.py $tag $2 0 $3 > $log 2>&1
  cp test/.temp/p2_passes_$tag/passes.json $O/$1_L$3.json 2>/dev/null
  echo "$(grep -h RESULT $log | tail -1), $(grep -h 'PASS_OVERLAP = ' test/.temp/p2_passes_$tag/parameters_FPGA.vh), RTL messages $(grep -cE '(pass_sequencer|pe_ctrl|pe_iact_unit|pe_wght_unit|pe_mac_unit): ' $log) ($(( $(date +%s) - start )) s)" >> $D/passes_log.txt
}
export -f one; export D O P
N=doc/demo_notebooks/vgg16_narrow_nm0
B=doc/demo_notebooks/cifar10_vgg16_narrow_model.pth
{ for l in 1 4 3 6 7 8 0 16 10 11 12 13 14 15; do echo nm50_ft $N/nm50_ft.pth $l; echo nm25_sr $N/nm25_sr.pth $l; done
  for l in 3 8 0; do echo base $B $l; done; } | xargs -P ${JOBS:-7} -L 1 bash -c 'one "$@"' _
echo "done" >> $D/passes_log.txt
