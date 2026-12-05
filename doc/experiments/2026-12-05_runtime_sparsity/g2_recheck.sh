#!/bin/bash
# g2_recheck.sh: after the testbench fix for the one G2 failure (2026-12-05 20:57). G2 (regression, runtime build "10")
# gave 265 / 266: test_bias_per_filter_trained_mnist simulated bit-exact (cocotb PASS) but its last assert counts the
# "bias per filter on" log lines (expects 3) and found 6: on a runtime build the testbench mapped every layer twice
# (once for the codes, once with the layer views). Fix: codes from the model's layer kinds
# (layer_formats.model_layer_kind), one mapping per layer. Runs after Vivado, from anywhere:
#   G2a the failing test on the runtime build "10" (as in G2)    G2b the same test on the default build
#   G2c test_runtime_formats.py (10 cases)                       U   the unit tests
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
D=$ROOT/doc/experiments/2026-12-05_runtime_sparsity
cd "$ROOT" || exit 1
export PATH=$ROOT/venv/bin:$PATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
unset SPARSITY_EN IACT_SPARSITY_EN WGHT_SPARSITY_EN SPARSITY_RUNTIME_EN OPENEYE_LAYER_MODES OPENEYE_SIM
log() { echo "$(date '+%F %T') $*" | tee -a "$D/verify.log"; }
T=test/cocotb_fpga/test_bias_per_filter.py::test_bias_per_filter_trained_mnist
log "g2_recheck at $(git log --oneline -1 | cut -c1-7) + working tree"
r=$(SPARSITY_RUNTIME_EN=1 OPENEYE_LAYER_MODES=10 OPENEYE_SKIP_FC_WRITE_CHECK=1 timeout 7200 \
    python -m pytest -q -p no:cacheprovider "$T" 2>&1 | tail -1)
log "G2a runtime 10 $T: $r"
r=$(OPENEYE_SKIP_FC_WRITE_CHECK=1 timeout 7200 python -m pytest -q -p no:cacheprovider "$T" 2>&1 | tail -1)
log "G2b default $T: $r"
r=$(OPENEYE_SKIP_FC_WRITE_CHECK=1 timeout 7200 python -m pytest -q -p no:cacheprovider \
    test/cocotb_fpga/test_runtime_formats.py 2>&1 | tail -1)
log "G2c test_runtime_formats.py: $r"
r=$(python -m pytest -q -p no:cacheprovider test/test_*.py 2>&1 | tail -1)
log "U unit: $r"
log "g2_recheck done"
