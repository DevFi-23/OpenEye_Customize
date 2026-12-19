#!/bin/bash
# RTL cycles of the variants: test_real_model.py::test_real_vgg16_narrow[0] on Verilator with the profiler, one
# checkpoint (OPENEYE_VGG16_CHECKPOINT) and one build mode per job: 11 = (1,1) default, 10 = (1,0) WGHT_SPARSITY_EN=0,
# 01 = (0,1) IACT_SPARSITY_EN=0, 00 = (0,0) SPARSITY_EN=0. Several workers can run at once: a job is taken with an atomic mkdir of rtl/.lock_<job>.
# Waits for each checkpoint. From the repository root:
#   bash doc/experiments/2026-12-10_sparsity_sweep/rtl_variants.sh        # one worker; start more for more parallelism
#   bash doc/experiments/2026-12-10_sparsity_sweep/rtl_variants.sh w50_ft:01 a70_ft:01   # only these jobs
# Output: <this dir>/rtl/<name>_<mode>.json (profile.json), result lines in <this dir>/rtl_log.txt.
cd "$(dirname "$0")/../../.."
D=doc/experiments/2026-12-10_sparsity_sweep
V=doc/demo_notebooks/vgg16_narrow_sparsity
JOBS="base:11 base:10 base:00"
for n in w30_ft w50_ft w70_ft w80_ft w90_ft w95_ft a60_ft a70_ft a80_ft a85_ft a90_ft w70a70_ft w70a85_ft w90a70_ft w90a85_ft; do
  JOBS="$JOBS $n:11 $n:10"
done
JOBS="$JOBS w90_ft:00 a85_ft:00 w90a85_ft:00"
for n in base w50_ft w70_ft w90_ft w95_ft a70_ft a80_ft a90_ft; do JOBS="$JOBS $n:01"; done
[ $# -gt 0 ] && JOBS="$*"
for job in $JOBS; do
  n=${job%:*}; m=${job#*:}
  [ -f $D/rtl/${n}_$m.json ] && continue
  mkdir $D/rtl/.lock_${n}_$m 2>/dev/null || continue
  ck=$V/$n.pth; [ $n = base ] && ck=doc/demo_notebooks/cifar10_vgg16_narrow_model.pth
  while ! grep -q "saved $ck " $D/variants_log.txt 2>/dev/null && [ $n != base ]; do sleep 30; done
  case $m in 11) extra="";; 10) extra="WGHT_SPARSITY_EN=0";; 01) extra="IACT_SPARSITY_EN=0";; 00) extra="SPARSITY_EN=0";; esac
  tag=_sw_${n}_$m
  start=$(date +%s)
  env $extra OPENEYE_SIM=verilator OPENEYE_PROFILE=1 OPENEYE_RUN_TAG=$tag OPENEYE_VGG16_CHECKPOINT=$ck \
    timeout 5400 venv/bin/python -m pytest -q -p no:cacheprovider \
    "test/cocotb_fpga/test_real_model.py::test_real_vgg16_narrow[0]" > test/.temp/rtl_sw_${n}_$m.log 2>&1
  rc=$?
  dir=test/.temp/test_cocotb_fpga_test_real_model.py_test_real_vgg16_narrow_0_$tag
  cls=$(grep -ho "DUT class [0-9]*" $dir/cocotb_sim.log 2>/dev/null | tail -1)
  [ $rc = 0 ] && cp $dir/profile.json $D/rtl/${n}_$m.json
  echo "$n $m: rc $rc, $cls, $(grep -o '"total_cycles": [0-9]*' $D/rtl/${n}_$m.json 2>/dev/null | head -1) ($(( $(date +%s) - start )) s)" >> $D/rtl_log.txt
done
