#!/bin/bash
# fc_check_run.sh <tag>: test_gemm_layer.py with the live FC activation write checker ON (no OPENEYE_SKIP_FC_WRITE_CHECK;
# the tests set OPENEYE_CHECK_FC_WRITES=1 themselves), Icarus, 6 at a time. The regression always skips this checker
# (bug #5, "false alarm" of 2026-10-19). From the repository root, alone.
D=doc/experiments/2026-12-07_v3_dense
T=${1:-fc_check_on}
export PATH=$PWD/venv/bin:$PATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
unset OPENEYE_SKIP_FC_WRITE_CHECK SPARSITY_EN IACT_SPARSITY_EN WGHT_SPARSITY_EN SPARSITY_RUNTIME_EN OPENEYE_LAYER_MODES \
      OPENEYE_SIM CHANNEL_CYCLE_WIDTH IACT_BUFFER_ADDR_WIDTH OPENEYE_ALLOW_UNSUPPORTED
mkdir -p $D/$T
venv/bin/python -m pytest --collect-only -q -p no:cacheprovider test/cocotb_fpga/test_gemm_layer.py | grep "::" > $D/$T/ids.txt
xargs -P 6 -I{} sh -c 'r=$(timeout 3600 venv/bin/python -m pytest -q -p no:cacheprovider "{}" 2>&1 | tail -1); echo "{} $r"' \
    < $D/$T/ids.txt | sort > $D/$T/results.txt
echo "$T: $(wc -l < $D/$T/ids.txt) run, $(grep -c ' passed' $D/$T/results.txt) passed, $(grep -vc ' passed' $D/$T/results.txt) other"
