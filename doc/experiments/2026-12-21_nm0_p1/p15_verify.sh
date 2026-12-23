#!/bin/bash
# N:M0 P1.5 (plan doc/experiments/2026-12-17_nm0_proposal/plan.md), the RTL gate G1, no RTL change. From the
# repository root, alone (nothing else simulating); do not edit hdl/, src/ or the tests while it runs (about 10 hours):
#   bash doc/experiments/2026-12-21_nm0_p1/p15_verify.sh [step ...]        (default: all steps, in this order)
# Steps (each logs one line to p15_verify.log; a named step runs again from the start, but reg_off_rest):
#   rtl       p15_rtl.sh, 6 workers: VGG16-narrow on Verilator, 8 checkpoints x 2 images flag on, nm50_ft / nm25_sr
#             image 0 flag off, base images 0, 1 flag off (20 runs)            G1a: all PASS; G1b from the profiles
#   base_off  the 12 baseline cases, (1,1), Verilator, flag off, vs doc/perf/baseline_2026-11-18 and the last saved
#             run doc/experiments/2026-12-07_bug27/p1_default                  G1c: no cycle change (but the known +1
#             of 32x3_f4_q32_dma32 vs 2026-11-18, V1 widths)
#   base_on   the same with OPENEYE_WGHT_BLOCK=longest (not a gate: which small cases the flag changes)
#   reg_off   the RTL regression (the 24 files of doc/experiments/2026-12-07_bug27/verify.sh, Icarus, 6 at a time,
#             OPENEYE_SKIP_FC_WRITE_CHECK not set), flag off                  G1c: all pass (test_real_vgg16_narrow
#             skips on Icarus)
#   reg_off_rest  resume reg_off after a stop: the tests of p15_regression_off/remaining_ids.txt into
#             p15_regression_off_rest/, then both parts added up in p15_regression_off/results_all.txt (and
#             fc_check_lines_all.txt, block_lines_all.txt)
#   reg_on    the same as reg_off with OPENEYE_WGHT_BLOCK=longest              G1c: all pass
# Stopped 2026-12-21 22:45 at the owner's request (machine shutdown) during reg_off: rtl, base_off, base_on done; reg_off
# 55 of 291 done (55 passed), the 6 running then were killed and are in remaining_ids.txt (236). Resume with
#   bash doc/experiments/2026-12-21_nm0_p1/p15_verify.sh reg_off_rest reg_on unit
#   reg_on_z50  the same as reg_on with OPENEYE_WGHT_ZERO_FRACTION=0.5 (half the weights of every conv zero,
#             DRAMContents.apply_wght_zero_fraction): short blocks on every platform of the regression (added
#             2026-12-22, the owner's choice: the plain regression has no weight zeros, 243 / 244 blocks dense)
#   unit      Python unit tests                                                G1d: all pass (949)
# Flag off = OPENEYE_WGHT_BLOCK=dense since 2026-12-23, when longest became the default (doc section 10); the runs of
# 2026-12-21/22 had the flag unset, which was the dense block then.
D=doc/experiments/2026-12-21_nm0_p1
cd "$(dirname "$0")/../../.."
export PATH=$PWD/venv/bin:$PATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
unset SPARSITY_EN IACT_SPARSITY_EN WGHT_SPARSITY_EN SPARSITY_RUNTIME_EN OPENEYE_LAYER_MODES OPENEYE_SIM \
      CHANNEL_CYCLE_WIDTH IACT_BUFFER_ADDR_WIDTH OPENEYE_LAYER_ONLY OPENEYE_RUN_TAG OPENEYE_LAYER_COUNT_ONLY \
      OPENEYE_ALLOW_UNSUPPORTED OPENEYE_SKIP_FC_WRITE_CHECK OPENEYE_CHECK_FC_WRITES OPENEYE_WGHT_BLOCK \
      OPENEYE_WGHT_LAYOUT OPENEYE_WGHT_ZERO_DENSE OPENEYE_WGHT_ZERO_FRACTION OPENEYE_WGHT_ZERO_PARITY OPENEYE_VGG16_CHECKPOINT OPENEYE_MEM OPENEYE_PROFILE OPENEYE_ACT_ROUND
log() { echo "$(date '+%F %T') $*" | tee -a $D/p15_verify.log; }
changes() { sed -n '/^## Summary/,$p' "$1" | grep -c "^| [^|]* | [0-9,]* | [0-9,]* | [-+]"; }   # cases with a cycle change
FILES="cocotb_fpga/test_conv_const cocotb_fpga/test_mnist_layers cocotb_fpga/test_gemm_layer cocotb_fpga/test_pooling
  cocotb_fpga/test_nets cocotb_fpga/test_dense_chain cocotb_fpga/test_glb_psum2 cocotb_fpga/test_int8_clamp
  cocotb_fpga/test_empty_pass cocotb_fpga/test_activation_rtl cocotb_fpga/test_real_model cocotb_fpga/test_cluster_rows1
  cocotb_fpga/test_quant_mantissa cocotb_fpga/test_stride cocotb_fpga/test_dense_mode cocotb_fpga/test_bias_per_filter
  cocotb_fpga/test_bug49 cocotb_fpga/test_dense_readout cocotb_fpga/test_cluster_columns1 cocotb_fpga/test_dense_input
  cocotb_fpga/test_runtime_formats cocotb_fpga/test_channel_widths_rtl cocotb_fpga/test_layer_only
  cocotb_ring_buffer/test_ring_buffer"
run_ids() {  # run_ids <out dir>: the tests of <out dir>/ids.txt, 6 at a time; then the FC check and block lines
    local out=$1; touch "$out/.start"
    xargs -P 6 -I{} sh -c \
        'r=$(timeout 7200 python -m pytest -q -p no:cacheprovider "{}" 2>&1 | tail -1); echo "{} $r"' \
        < "$out/ids.txt" > "$out/results.txt"
    find test/.temp -name cocotb_sim.log -newer "$out/.start" -print0 | xargs -0 grep -hE "FC activation RAM check \(.*\): (pass|FAIL): " \
        | sed 's/^ *[0-9.]*ns *INFO *cocotb *//' > "$out/fc_check_lines.txt"
    find test/.temp -name cocotb_sim.log -newer "$out/.start" -print0 | xargs -0 grep -HoE "layer [0-9]+: weight block [0-9]+ of [0-9]+ words" \
        | sed 's|^test/.temp/||; s|/cocotb_sim.log:| |' | sort > "$out/block_lines.txt"
    summary "$out/ids.txt" "$out/results.txt" "$out/fc_check_lines.txt" "$out/block_lines.txt"
}
summary() {  # summary <ids> <results> <fc lines> <block lines>
    local shorter; shorter=$(awk '$(NF-3) < $(NF-1)' "$4" | wc -l)
    echo "$(wc -l < "$1") run, $(grep -c ' passed' "$2") passed, $(grep -c ' skipped' "$2") skipped, $(grep -vcE ' passed| skipped' "$2") other; $(wc -l < "$3") Dense layers checked ($(grep -c ': FAIL:' "$3") FAIL); $(wc -l < "$4") weight block lines, $shorter shorter than dense"
}
regression() {  # regression <out dir>: the tests of FILES
    local out=$1; mkdir -p "$out"; : > "$out/ids.txt"
    for f in $FILES; do
        python -m pytest --collect-only -q -p no:cacheprovider test/$f.py | grep "::" >> "$out/ids.txt"
    done
    run_ids "$out"
}
rest() {  # rest <out dir>: resume a stopped regression from <out dir>/remaining_ids.txt, then add both parts up
    local out=$1 r=$1_rest
    mkdir -p "$r"; cp "$out/remaining_ids.txt" "$r/ids.txt"
    echo "rest: $(run_ids "$r")"
    cat "$out/results.txt" "$r/results.txt" > "$out/results_all.txt"
    cat "$out/fc_check_lines_part1.txt" "$r/fc_check_lines.txt" > "$out/fc_check_lines_all.txt"
    cat "$out/block_lines_part1.txt" "$r/block_lines.txt" > "$out/block_lines_all.txt"
    echo "; total: $(summary "$out/ids.txt" "$out/results_all.txt" "$out/fc_check_lines_all.txt" "$out/block_lines_all.txt")"
}
profile() {  # profile <name>: the 12 baseline cases into $D/p15_<name>, report p15_<name>.log
    rm -rf $D/p15_$1
    OPENEYE_SIM=verilator python tools/run_profile.py --jobs 4 --compare doc/perf/baseline_2026-11-18 \
        --compare doc/experiments/2026-12-07_bug27/p1_default --clock-mhz 250 --save $D/p15_$1 > $D/p15_$1.log 2>&1
    echo "exit $? ($(grep -c '  PASS' $D/p15_$1.log) PASS, $(grep -c '  FAIL' $D/p15_$1.log) FAIL); cases with a cycle change (per comparison): $(sed -n '/^## Summary/,$p' $D/p15_$1.log | grep -c '^| [^|]* | [0-9,]* | [0-9,]* | [-+]')"
}
STEPS="${*:-rtl base_off base_on reg_off reg_on unit}"
log "start at $(git log --oneline -1 | cut -c1-7) + working tree, steps: $STEPS"
for step in $STEPS; do
    case $step in
    rtl)
        for w in 1 2 3 4 5 6; do bash $D/p15_rtl.sh > /dev/null 2>&1 & sleep 20; done
        wait
        log "rtl: $(grep -c ': rc 0,' $D/p15_rtl_log.txt) rc 0, $(grep -vc ': rc 0,' $D/p15_rtl_log.txt) other, of $(grep -c . $D/p15_rtl_log.txt) (p15_rtl_log.txt)";;
    base_off) log "base_off: $(export OPENEYE_WGHT_BLOCK=dense; profile base_off)";;
    base_on) log "base_on: $(export OPENEYE_WGHT_BLOCK=longest; profile base_on)";;
    reg_off) log "reg_off: $(export OPENEYE_WGHT_BLOCK=dense; regression $D/p15_regression_off)";;
    reg_off_rest) log "reg_off_rest: $(export OPENEYE_WGHT_BLOCK=dense; rest $D/p15_regression_off)";;
    reg_on_z50) log "reg_on_z50: $(export OPENEYE_WGHT_BLOCK=longest OPENEYE_WGHT_ZERO_FRACTION=0.5; regression $D/p15_regression_on_z50)";;
    reg_on) log "reg_on: $(export OPENEYE_WGHT_BLOCK=longest; regression $D/p15_regression_on)";;
    unit)
        python -m pytest -q -p no:cacheprovider test/test_*.py > $D/p15_unit_tests.log 2>&1
        log "unit: exit $?, $(tail -1 $D/p15_unit_tests.log)";;
    *) log "unknown step $step";;
    esac
done
log "done"
