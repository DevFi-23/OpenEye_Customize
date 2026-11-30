#!/bin/bash
# rerun_t3.sh: Table 3 sparse, then dense, one after the other (the first run of verify.sh ran them at the same time
# and they overwrote each other's test/.temp directories). Waits until verify.sh has finished. From the repository root.
D=doc/experiments/2026-11-30_s1_split
C=doc/experiments/2026-11-22_bug50_51/compare_profiles.py
export PATH=$PWD/venv/bin:$PATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
log() { echo "$(date '+%F %T') $*" | tee -a $D/verify.log; }
until grep -q " done" $D/verify.log; do sleep 60; done
log "rerun Table 3 (sequential)"
venv/bin/python tools/paper_table3.py --run --jobs 6 --save $D/t3_sparse --report $D/t3_sparse.md > $D/t3_sparse.log 2>&1
venv/bin/python $C doc/perf/paper_table3_2026-11-18 $D/t3_sparse > $D/t3_sparse_compare.txt 2>&1
log "Table 3 sparse: $(grep identical $D/t3_sparse_compare.txt)"
SPARSITY_EN=0 venv/bin/python tools/paper_table3.py --run --jobs 6 --save $D/t3_dense --report $D/t3_dense.md > $D/t3_dense.log 2>&1
venv/bin/python $C doc/perf/paper_table3_2026-11-18_dense $D/t3_dense > $D/t3_dense_compare.txt 2>&1
log "Table 3 dense: $(grep identical $D/t3_dense_compare.txt)"
log "rerun done"
