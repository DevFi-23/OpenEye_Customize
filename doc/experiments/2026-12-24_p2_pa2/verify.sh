#!/bin/bash
# N:M0 P2 stage 2 (PA2, doc/experiments/2026-12-23_p2_design.md section 8, gates of P2.5). From the repository
# root; do not edit hdl/, src/ or the tests while it runs:
#   bash doc/experiments/2026-12-24_p2_pa2/verify.sh <step ...>
# Steps (each logs one line to verify.log):
#   base0 / base2   the 12 baseline cases on Verilator with PASS_OVERLAP 0 / 2. base0 against the run saved before P2
#                   (p15_base_on, 2026-12-21, same streams): no cycle may change
#   reg0 / reg2     the RTL regression (Icarus) with PASS_OVERLAP 0 / 2: all pass, no error message from the RTL blocks
#   reg2wz          the same with 2 and half of the random weights zero (OPENEYE_WGHT_ZERO_FRACTION=0.5)
#   unit            Python and RTL block unit tests
# RTL error messages ($error) do not stop Icarus and are not in cocotb_sim.log; they are counted in pytest's own output
# (checked with an always-true $error). Verilator stops at the first one, so there a pass means none.
# One regression at a time and nothing else simulating beside it (some tests share their run directory).
# JOBS=<n>: tests at a time (default 6). Results: base<v>/, base<v>.log, regression_po<v>/ (regression_po2_wz50/).
D=doc/experiments/2026-12-24_p2_pa2
cd "$(dirname "$0")/../../.."
export PATH=$PWD/venv/bin:$PATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
for v in $(env | grep -oE '^(OPENEYE_[A-Z0-9_]*|[A-Z_]*SPARSITY[A-Z_]*|CHANNEL_CYCLE_WIDTH|IACT_BUFFER_ADDR_WIDTH|PASS_OVERLAP)='); do
    unset "${v%=}"
done
J=${JOBS:-6}
log() { echo "$(date '+%F %T') $*" | tee -a $D/verify.log; }
FILES="cocotb_fpga/test_conv_const cocotb_fpga/test_mnist_layers cocotb_fpga/test_gemm_layer cocotb_fpga/test_pooling
  cocotb_fpga/test_nets cocotb_fpga/test_dense_chain cocotb_fpga/test_glb_psum2 cocotb_fpga/test_int8_clamp
  cocotb_fpga/test_empty_pass cocotb_fpga/test_activation_rtl cocotb_fpga/test_real_model cocotb_fpga/test_cluster_rows1
  cocotb_fpga/test_quant_mantissa cocotb_fpga/test_stride cocotb_fpga/test_dense_mode cocotb_fpga/test_bias_per_filter
  cocotb_fpga/test_bug49 cocotb_fpga/test_dense_readout cocotb_fpga/test_cluster_columns1 cocotb_fpga/test_dense_input
  cocotb_fpga/test_runtime_formats cocotb_fpga/test_channel_widths_rtl cocotb_fpga/test_layer_only
  cocotb_fpga/test_pass_overlap cocotb_ring_buffer/test_ring_buffer"
regression() {  # regression <PASS_OVERLAP> <suffix>
    local out=$D/regression_po$1$2; mkdir -p "$out"; : > "$out/ids.txt"
    for f in $FILES; do
        # test_pass_overlap sets PASS_OVERLAP and the zero fractions itself, so it is the same run in every regression:
        # it runs in reg2 only
        [ "$1$2" != 2 ] && [ $f = cocotb_fpga/test_pass_overlap ] && continue
        python -m pytest --collect-only -q -p no:cacheprovider test/$f.py | grep "::" >> "$out/ids.txt"
    done
    : > "$out/rtl_messages.txt"
    PASS_OVERLAP=$1 OPENEYE_RUN_TAG=_po$1reg$2 xargs -P "$J" -I{} sh -c \
        'l=$(mktemp test/.temp/pa2reg.XXXXXX); timeout 7200 python -m pytest -q -p no:cacheprovider "{}" > $l 2>&1; r=$(tail -1 $l)
         m=$(grep -cE "ERROR: .*\.v:[0-9]+:" $l); s=$(grep -c "cocotb.regression" $l)
         [ $m != 0 ] && grep -hE "ERROR: .*\.v:[0-9]+:" $l | head -20 | sed "s|^|{} |" >> '"$out"'/rtl_messages.txt
         rm -f $l; echo "{} rtl_messages=$m sim_lines=$s $r"' \
        < "$out/ids.txt" > "$out/results.txt"
    echo "$(wc -l < "$out/ids.txt") run, $(grep -c ' passed' "$out/results.txt") passed, $(grep -c ' skipped' "$out/results.txt") skipped, $(grep -vcE ' passed| skipped' "$out/results.txt") other; tests with RTL error messages: $(grep -vc 'rtl_messages=0 ' "$out/results.txt"), without the simulator's output: $(grep -c ' sim_lines=0 ' "$out/results.txt")"
}
baseline() {  # baseline <PASS_OVERLAP>
    rm -rf $D/base$1
    PASS_OVERLAP=$1 OPENEYE_SIM=verilator python tools/run_profile.py --jobs 4 \
        --compare doc/experiments/2026-12-21_nm0_p1/p15_base_on --clock-mhz 250 --save $D/base$1 > $D/base$1.log 2>&1
    echo "exit $? ($(grep -c '  PASS' $D/base$1.log) PASS, $(grep -c '  FAIL' $D/base$1.log) FAIL); cases with a cycle change: $(sed -n '/^## Summary/,$p' $D/base$1.log | grep -c '^| [^|]* | [0-9,]* | [0-9,]* | [-+]')"
}
log "start at $(git log --oneline -1 | cut -c1-7) + working tree, steps: $*"
for step in "$@"; do
    case $step in
    base0|base1|base2) log "$step: $(baseline ${step#base})";;
    reg0|reg1|reg2) log "$step: $(regression ${step#reg})";;
    reg2wz) log "$step: $(OPENEYE_WGHT_ZERO_FRACTION=0.5 regression 2 _wz50)";;
    unit)
        python -m pytest -q -p no:cacheprovider test/test_*.py test/cocotb_pe_b test/cocotb_pass_sequencer > $D/unit_tests.log 2>&1
        log "unit: exit $?, $(tail -1 $D/unit_tests.log)";;
    *) log "unknown step $step";;
    esac
done
log "done"
