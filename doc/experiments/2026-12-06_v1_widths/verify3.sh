#!/bin/bash
# verify3.sh: G1 of verify2.sh gave 268 / 274; the 6 others were all of test_dense_input.py (Dense, K 4096..8136),
# refused in stream generation by the overflow guard: iact_size_c and psum_size_x (12 bit) overflow on these layers,
# and the field survey (overflow_survey.py) skipped Dense layers. Both fields are harmless on a fully connected layer
# (generator._harmless_dense_size, doc/experiments/2026-12-06_v1_widths.md section 2.2). This reruns the whole file
# (Icarus, default build, 6 at a time) with the fixed guard. From the repository root, alone.
D=doc/experiments/2026-12-06_v1_widths
export PATH=$PWD/venv/bin:$PATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
unset SPARSITY_EN IACT_SPARSITY_EN WGHT_SPARSITY_EN SPARSITY_RUNTIME_EN OPENEYE_LAYER_MODES OPENEYE_SIM \
      CHANNEL_CYCLE_WIDTH IACT_BUFFER_ADDR_WIDTH OPENEYE_LAYER_ONLY OPENEYE_RUN_TAG OPENEYE_LAYER_COUNT_ONLY
log() { echo "$(date '+%F %T') $*" | tee -a $D/verify.log; }
out=$D/regression_default/rerun_dense_input
mkdir -p $out
venv/bin/python -m pytest --collect-only -q -p no:cacheprovider test/cocotb_fpga/test_dense_input.py | grep "::" > $out/ids.txt
OPENEYE_SKIP_FC_WRITE_CHECK=1 xargs -P 6 -I{} sh -c \
    'r=$(timeout 7200 venv/bin/python -m pytest -q -p no:cacheprovider "{}" 2>&1 | tail -1); echo "{} $r"' \
    < $out/ids.txt > $out/results.txt
log "G1b test_dense_input after the Dense guard fix: $(wc -l < $out/ids.txt) run, $(grep -c ' passed' $out/results.txt) passed, $(grep -vc ' passed' $out/results.txt) other"
