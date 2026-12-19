#!/bin/bash
# VGG16-narrow (doc/demo_notebooks/cifar10_vgg16_narrow_model.pth) on the RTL with the toolchain's rounding to nearest
# (onnx2model, OPENEYE_ACT_ROUND default 1), in the four sparsity build modes, with the profiler:
# test_real_vgg16_narrow[<image>] on Verilator; 11 = (1,1) default, 10 = (1,0) WGHT_SPARSITY_EN=0,
# 01 = (0,1) IACT_SPARSITY_EN=0, 00 = (0,0) SPARSITY_EN=0. mnist:<image> runs test_real_model[<image>] (default mode).
# Several workers can run at once: a job is taken with an atomic mkdir of rtl/.lock_<job>. From the repository root:
#   bash doc/experiments/2026-12-11_act_round/run_rtl.sh                  # one worker; start more for more parallelism
#   bash doc/experiments/2026-12-11_act_round/run_rtl.sh 11:0 10:0        # only these jobs
# Output: <this dir>/rtl/vgg_<mode>_<image>.json / mnist_<image>.json (profile.json), result lines in rtl_log.txt.
cd "$(dirname "$0")/../../.."
D=doc/experiments/2026-12-11_act_round
JOBS="11:0 10:0 01:0 00:0 11:1 10:1 01:1 00:1 mnist:0 mnist:1"
[ $# -gt 0 ] && JOBS="$*"
for job in $JOBS; do
  m=${job%:*}; i=${job#*:}
  if [ $m = mnist ]; then name=mnist_$i; test="test/cocotb_fpga/test_real_model.py::test_real_model[$i]"; extra=""
       dir_base=test_cocotb_fpga_test_real_model.py_test_real_model_${i}_
  else name=vgg_${m}_$i; test="test/cocotb_fpga/test_real_model.py::test_real_vgg16_narrow[$i]"
       dir_base=test_cocotb_fpga_test_real_model.py_test_real_vgg16_narrow_${i}_
       case $m in 11) extra="";; 10) extra="WGHT_SPARSITY_EN=0";; 01) extra="IACT_SPARSITY_EN=0";; 00) extra="SPARSITY_EN=0";; esac
  fi
  [ -f $D/rtl/$name.json ] && continue
  mkdir $D/rtl/.lock_$name 2>/dev/null || continue
  tag=_ar_$name
  start=$(date +%s)
  env $extra OPENEYE_SIM=verilator OPENEYE_PROFILE=1 OPENEYE_RUN_TAG=$tag \
    timeout 5400 venv/bin/python -m pytest -q -p no:cacheprovider "$test" > test/.temp/rtl$tag.log 2>&1
  rc=$?
  dir=test/.temp/$dir_base$tag
  cls=$(grep -ho "DUT class [0-9]*" $dir/cocotb_sim.log 2>/dev/null | tail -1)
  [ $rc = 0 ] && cp $dir/profile.json $D/rtl/$name.json
  echo "$name: rc $rc, $cls, $(grep -o '"total_cycles": [0-9]*' $D/rtl/$name.json 2>/dev/null | head -1) ($(( $(date +%s) - start )) s)" >> $D/rtl_log.txt
  rmdir $D/rtl/.lock_$name
done
