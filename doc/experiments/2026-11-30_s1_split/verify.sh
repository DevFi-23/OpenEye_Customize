#!/bin/bash
# verify.sh: checks of step S1 of the sparsity split (IACT_SPARSITY_EN / WGHT_SPARSITY_EN outside the PE), from the
# repository root (about 2.5 hours). The flags default to SPARSITY_EN, so every run must be identical to the baselines:
#   1. the 12 profiler cases on Verilator (OPENEYE_SIM=verilator, cycle-identical to Icarus, 2026-11-30) against
#      doc/perf/baseline_2026-11-18;
#   2. Table 3 sparse, then dense (Icarus, 6 jobs; one after the other) against paper_table3_2026-11-18 / _dense;
#   3. Table 3 with ReLU (sparse) and the full RTL regression (Icarus, 6 jobs each, both at once).
# Unit tests and lint ran before (README_FI log). Results in doc/experiments/2026-11-30_s1_split/.
D=doc/experiments/2026-11-30_s1_split
C=doc/experiments/2026-11-22_bug50_51/compare_profiles.py
export PATH=$PWD/venv/bin:$PATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
log() { echo "$(date '+%F %T') $*" | tee -a $D/verify.log; }
log "start"
OPENEYE_SIM=verilator venv/bin/python tools/run_profile.py --jobs 4 --compare doc/perf/baseline_2026-11-18 --clock-mhz 250 \
    --report $D/baseline12.md > $D/baseline12.log 2>&1
log "baseline12 exit $? ($(grep -c '  PASS' $D/baseline12.log) PASS)"
# Sparse and dense one after the other: both use the same test ids (test_profile.py::test_profile_paper[...]) and so
# the same test/.temp/<id>/ directories; run at the same time they overwrite each other's build and profiles (seen on
# the first run, t3_*_parallel_invalid).
venv/bin/python tools/paper_table3.py --run --jobs 6 --save $D/t3_sparse --report $D/t3_sparse.md > $D/t3_sparse.log 2>&1
SPARSITY_EN=0 venv/bin/python tools/paper_table3.py --run --jobs 6 --save $D/t3_dense --report $D/t3_dense.md > $D/t3_dense.log 2>&1
venv/bin/python $C doc/perf/paper_table3_2026-11-18 $D/t3_sparse > $D/t3_sparse_compare.txt 2>&1
venv/bin/python $C doc/perf/paper_table3_2026-11-18_dense $D/t3_dense > $D/t3_dense_compare.txt 2>&1
log "Table 3 sparse: $(grep identical $D/t3_sparse_compare.txt); dense: $(grep identical $D/t3_dense_compare.txt)"
venv/bin/python doc/experiments/2026-11-17_paper_dense_sparse/run_relu.py $D/t3_relu 6 > $D/t3_relu.log 2>&1 &
mkdir -p $D/regression
doc/experiments/2026-11-07_bug41_stride/regression.sh $D/regression > $D/regression/summary.txt 2>&1 &
wait
venv/bin/python $C doc/perf/paper_table3_2026-11-18_relu_sparse $D/t3_relu > $D/t3_relu_compare.txt 2>&1
log "Table 3 ReLU: $(grep identical $D/t3_relu_compare.txt)"
log "regression: $(head -4 $D/regression/summary.txt | tr '\n' ' ')"
log "done"
