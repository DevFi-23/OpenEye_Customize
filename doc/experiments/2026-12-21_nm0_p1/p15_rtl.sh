#!/bin/bash
# N:M0 P1.5 (plan doc/experiments/2026-12-17_nm0_proposal/plan.md): VGG16-narrow on the RTL (Verilator, profiler),
# test_real_model.py::test_real_vgg16_narrow[<image>], one checkpoint, flag and image per job:
#   on  = OPENEYE_WGHT_BLOCK=longest (each CSC conv's weight block = its longest encoded block, P1.3)
#   off = OPENEYE_WGHT_BLOCK=dense (the dense block; when P1.5 ran, 2026-12-21, this was the unset flag)
#   default = the flag unset (longest since 2026-12-23, doc section 10)
# Jobs <name>:<on|off|default>:<image>: the 8 checkpoints of the gate x images 0, 1 with the flag on; flag off on image 0 of
# nm50_ft and nm25_sr (P1.6); flag off on images 0 and 1 of base (G1b, base on = off outside conv 0, on the same
# build and day; added to the plan's 18 runs).
# Several workers can run at once: a job is taken with an atomic mkdir of p15_rtl/.lock_<job>; each job has its own
# OPENEYE_RUN_TAG (_p1_<name>_<flag>_<image>), so no two runs share a temp dir. From the repository root:
#   bash doc/experiments/2026-12-21_nm0_p1/p15_rtl.sh                    # one worker; start more for more parallelism
#   bash doc/experiments/2026-12-21_nm0_p1/p15_rtl.sh edge50:on:0        # only these jobs
# Output: <this dir>/p15_rtl/<name>_<flag>_<image>.json (profile.json) and .blocks.txt (the "weight block" lines of
# the run), result lines in <this dir>/p15_rtl_log.txt. A finished job (its .json) is skipped: delete it to run again.
cd "$(dirname "$0")/../../.."
D=doc/experiments/2026-12-21_nm0_p1
O=$D/p15_rtl
V=doc/demo_notebooks
mkdir -p $O
JOBS=""
for n in edge50 edge25 nm50_os nm25_os nm50_ft nm25_sr w80_ft base; do
  for img in 0 1; do JOBS="$JOBS $n:on:$img"; done
done
JOBS="$JOBS nm50_ft:off:0 nm25_sr:off:0 base:off:0 base:off:1"
[ $# -gt 0 ] && JOBS="$*"
for job in $JOBS; do
  IFS=: read -r n flag img <<< "$job"
  name=${n}_${flag}_$img
  [ -f $O/$name.json ] && continue
  mkdir $O/.lock_$name 2>/dev/null || continue
  case $n in
    base) ck=$V/cifar10_vgg16_narrow_model.pth;;
    w80_ft) ck=$V/vgg16_narrow_sparsity/w80_ft.pth;;
    *) ck=$V/vgg16_narrow_nm0/$n.pth;;
  esac
  case $flag in
    on) flag_env="OPENEYE_WGHT_BLOCK=longest";;
    off) flag_env="OPENEYE_WGHT_BLOCK=dense";;
    default) flag_env="-u OPENEYE_WGHT_BLOCK";;
    *) echo "$name: unknown flag $flag" >> $D/p15_rtl_log.txt; rmdir $O/.lock_$name; continue;;
  esac
  tag=_p1_$name
  start=$(date +%s)
  env $flag_env OPENEYE_SIM=verilator OPENEYE_PROFILE=1 OPENEYE_RUN_TAG=$tag OPENEYE_VGG16_CHECKPOINT=$ck \
    timeout 5400 venv/bin/python -m pytest -q -p no:cacheprovider \
    "test/cocotb_fpga/test_real_model.py::test_real_vgg16_narrow[$img]" > test/.temp/rtl$tag.log 2>&1
  rc=$?
  dir=test/.temp/test_cocotb_fpga_test_real_model.py_test_real_vgg16_narrow_${img}_$tag
  cls=$(grep -ho "DUT class [0-9]*" $dir/cocotb_sim.log 2>/dev/null | tail -1)
  grep -ho "layer [0-9]*: weight block [0-9]* of [0-9]* words.*" $dir/cocotb_sim.log > $O/$name.blocks.txt 2>/dev/null
  [ $rc = 0 ] && cp $dir/profile.json $O/$name.json
  echo "$name: rc $rc, $cls, $(grep -o '"total_cycles": [0-9]*' $O/$name.json 2>/dev/null | head -1), $(grep -c . $O/$name.blocks.txt) block lines ($(( $(date +%s) - start )) s)" >> $D/p15_rtl_log.txt
  rmdir $O/.lock_$name
done
