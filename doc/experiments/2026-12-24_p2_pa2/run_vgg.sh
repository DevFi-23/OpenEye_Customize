#!/bin/bash
# N:M0 P2 stage 2 (PA2, doc/experiments/2026-12-23_p2_design.md): VGG16-narrow on the RTL with the profiler,
# test_real_model.py::test_real_vgg16_narrow[<image>], one model, PASS_OVERLAP value, image and simulator per job.
# The test compares every layer's result with the integer model, so a pass means bit-exact.
# Jobs <model>:<PASS_OVERLAP>:<image>:verilator (the test skips on Icarus; there run_passes.sh runs the layers one by one); models nm50_ft (50 % zero weights), nm25_sr (25 %), base.
# Several workers can run at once: a job is taken with an atomic mkdir; every job has its own OPENEYE_RUN_TAG.
# From the repository root:
#   bash doc/experiments/2026-12-24_p2_pa2/run_vgg.sh                       # one worker, every job
#   bash doc/experiments/2026-12-24_p2_pa2/run_vgg.sh nm50_ft:2:0:verilator # only these jobs
# Output: rtl/<model>_po<value>_<image>_<simulator>.json (profile.json), result lines in vgg_log.txt. A finished job
# (its .json) is skipped: delete it to run again.
cd "$(dirname "$0")/../../.."
D=doc/experiments/2026-12-24_p2_pa2
O=$D/rtl
V=doc/demo_notebooks
mkdir -p $O
JOBS=""
for sim in verilator; do for po in 2 1 0; do for img in 0 1; do for n in nm50_ft nm25_sr base; do
  JOBS="$JOBS $n:$po:$img:$sim"
done; done; done; done
[ $# -gt 0 ] && JOBS="$*"
for job in $JOBS; do
  IFS=: read -r n po img sim <<< "$job"
  name=${n}_po${po}_${img}_$sim
  [ -f $O/$name.json ] && continue
  mkdir $O/.lock_$name 2>/dev/null || continue
  case $n in
    base) ck=$V/cifar10_vgg16_narrow_model.pth;;
    *) ck=$V/vgg16_narrow_nm0/$n.pth;;
  esac
  tag=_pa2_$name
  start=$(date +%s)
  env -u OPENEYE_WGHT_BLOCK -u OPENEYE_MEM PASS_OVERLAP=$po OPENEYE_SIM=$sim OPENEYE_PROFILE=1 OPENEYE_RUN_TAG=$tag \
    OPENEYE_VGG16_CHECKPOINT=$ck timeout 10800 venv/bin/python -m pytest -q -p no:cacheprovider \
    "test/cocotb_fpga/test_real_model.py::test_real_vgg16_narrow[$img]" > test/.temp/rtl$tag.log 2>&1
  rc=$?
  dir=test/.temp/test_cocotb_fpga_test_real_model.py_test_real_vgg16_narrow_${img}_$tag
  cls=$(grep -ho "DUT class [0-9]*" $dir/cocotb_sim.log 2>/dev/null | tail -1)
  # $error of the RTL blocks: Verilator stops at the first one (rc != 0); on Icarus it is a line of pytest's output
  errs=$(grep -cE "[a-zA-Z_]+\.v:[0-9]+: (Assertion|Verilog)|ERROR: .*\.v:[0-9]+:" test/.temp/rtl$tag.log)
  [ $rc = 0 ] && cp $dir/profile.json $O/$name.json
  echo "$name: rc $rc, $cls, $(grep -o '"total_cycles": [0-9]*' $O/$name.json 2>/dev/null | head -1), RTL messages $errs ($(( $(date +%s) - start )) s)" >> $D/vgg_log.txt
  rmdir $O/.lock_$name
done
