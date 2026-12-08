#!/bin/bash
# verify.sh: D1 (bug #5), the read-side FC activation RAM check (rtl_test_utils.check_fc_activation_ram) on by
# default for every Dense layer under Icarus, OPENEYE_SKIP_FC_WRITE_CHECK no longer set by the regression. From the
# repository root, alone; do not edit hdl/, src/ or the tests while it runs. No RTL change: the Verilator runs (P1,
# Table 3) do not run the check and are not repeated.
#   U  Python unit tests (test/test_*.py)                       expected: 752 + 49 (test_fc_activation_ram.py)
#   G1 test_gemm_layer 63 (Icarus, 6 at a time)                 expected: 63 / 63 (before: 40 / 63 without SKIP)
#   G2 full RTL regression, the 24 files of doc/experiments/2026-12-07_bug27/verify.sh, without
#      OPENEYE_SKIP_FC_WRITE_CHECK                              expected: 287 / 287; every Dense layer checked, pass
D=doc/experiments/2026-12-07_d1_fc_check
export PATH=$PWD/venv/bin:$PATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
unset SPARSITY_EN IACT_SPARSITY_EN WGHT_SPARSITY_EN SPARSITY_RUNTIME_EN OPENEYE_LAYER_MODES OPENEYE_SIM \
      CHANNEL_CYCLE_WIDTH IACT_BUFFER_ADDR_WIDTH OPENEYE_LAYER_ONLY OPENEYE_RUN_TAG OPENEYE_LAYER_COUNT_ONLY \
      OPENEYE_ALLOW_UNSUPPORTED OPENEYE_SKIP_FC_WRITE_CHECK OPENEYE_CHECK_FC_WRITES
log() { echo "$(date '+%F %T') $*" | tee -a $D/verify.log; }
run_ids() {  # run_ids <out dir>: the tests of <out dir>/ids.txt, 6 at a time
    local out=$1
    xargs -P 6 -I{} sh -c \
        'r=$(timeout 7200 venv/bin/python -m pytest -q -p no:cacheprovider "{}" 2>&1 | tail -1); echo "{} $r"' \
        < "$out/ids.txt" > "$out/results.txt"
    echo "$(wc -l < "$out/ids.txt") run, $(grep -c ' passed' "$out/results.txt") passed, $(grep -vc ' passed' "$out/results.txt") other"
}
fc_lines() {  # fc_lines <marker> <out file>: the check's log lines of the runs newer than <marker>
    # one summary line per checked layer ("...: pass: ..." / "...: FAIL: ..."); the WARNING and AssertionError
    # lines of a failing check repeat the message and are not counted (the first G2 run counted them: 163 lines)
    find test/.temp -name cocotb_sim.log -newer "$1" -print0 | xargs -0 grep -hE "FC activation RAM check \(.*\): (pass|FAIL): " \
        | sed 's/^ *[0-9.]*ns *INFO *cocotb *//' > "$2"
    echo "$(wc -l < "$2") Dense layers checked: $(grep -c ': pass:' "$2") pass, $(grep -c ': FAIL:' "$2") FAIL"
}
# Second round (after the padding rule, section 5 of the doc): ./verify.sh round2 runs U and G2 again into
# U_unit_round2.log and regression_round2/ (G1 is part of G2).
# round2-rest: round 2 was stopped on 2026-12-07 23:51 (machine shutdown) after 269 of 287 tests (269 passed); this
# runs the 18 left (regression_round2/remaining_ids.txt) into regression_round2_rest/ and adds them up.
if [ "${1:-}" = round2-rest ]; then
    log "start round2-rest at $(git log --oneline -1 | cut -c1-7) + working tree"
    O=$D/regression_round2_rest; mkdir -p $O && touch $O/.start && cp $D/regression_round2/remaining_ids.txt $O/ids.txt
    log "G2 regression (round2-rest): $(run_ids $O); $(fc_lines $O/.start $O/fc_check_lines.txt)"
    cat $D/regression_round2/results_passed.txt $O/results.txt > $D/regression_round2/results_all.txt
    cat $D/regression_round2/fc_check_lines_before_stop.txt $O/fc_check_lines.txt > $D/regression_round2/fc_check_lines_all.txt
    A=$D/regression_round2/results_all.txt; F=$D/regression_round2/fc_check_lines_all.txt
    log "G2 regression (round2 total): $(wc -l < $A) run, $(grep -c ' passed' $A) passed, $(grep -vc ' passed' $A) other; $(wc -l < $F) Dense layers checked: $(grep -c ': pass:' $F) pass, $(grep -c ': FAIL:' $F) FAIL"
    log "done (round2-rest)"
    exit 0
fi
R=${1:-}
log "start${R:+ $R} at $(git log --oneline -1 | cut -c1-7) + working tree"
# the raw pytest output (absolute paths) stays out of the repository: test/.temp/d1_U_unit*.log
venv/bin/python -m pytest -q -p no:cacheprovider test/test_*.py > test/.temp/d1_U_unit${R:+_$R}.log 2>&1
log "U unit tests${R:+ ($R)}: $(tail -1 test/.temp/d1_U_unit${R:+_$R}.log)"
if [ -n "$R" ]; then
    mkdir -p $D/regression_$R && touch $D/regression_$R/.start && cp $D/regression/ids.txt $D/regression_$R/ids.txt
    log "G2 regression ($R): $(run_ids $D/regression_$R); $(fc_lines $D/regression_$R/.start $D/regression_$R/fc_check_lines.txt)"
    log "done ($R)"
    exit 0
fi

mkdir -p $D/gemm && touch $D/gemm/.start
venv/bin/python -m pytest --collect-only -q -p no:cacheprovider test/cocotb_fpga/test_gemm_layer.py | grep "::" > $D/gemm/ids.txt
log "G1 test_gemm_layer: $(run_ids $D/gemm); $(fc_lines $D/gemm/.start $D/gemm/fc_check_lines.txt)"

mkdir -p $D/regression && touch $D/regression/.start && : > $D/regression/ids.txt
for f in cocotb_fpga/test_conv_const cocotb_fpga/test_mnist_layers cocotb_fpga/test_gemm_layer \
         cocotb_fpga/test_pooling cocotb_fpga/test_nets cocotb_fpga/test_dense_chain cocotb_fpga/test_glb_psum2 \
         cocotb_fpga/test_int8_clamp cocotb_fpga/test_empty_pass cocotb_fpga/test_activation_rtl \
         cocotb_fpga/test_real_model cocotb_fpga/test_cluster_rows1 cocotb_fpga/test_quant_mantissa \
         cocotb_fpga/test_stride cocotb_fpga/test_dense_mode cocotb_fpga/test_bias_per_filter cocotb_fpga/test_bug49 \
         cocotb_fpga/test_dense_readout cocotb_fpga/test_cluster_columns1 cocotb_fpga/test_dense_input \
         cocotb_fpga/test_runtime_formats cocotb_fpga/test_channel_widths_rtl cocotb_fpga/test_layer_only \
         cocotb_ring_buffer/test_ring_buffer; do
    venv/bin/python -m pytest --collect-only -q -p no:cacheprovider test/$f.py | grep "::" >> $D/regression/ids.txt
done
log "G2 regression: $(run_ids $D/regression); $(fc_lines $D/regression/.start $D/regression/fc_check_lines.txt)"
log "done"
