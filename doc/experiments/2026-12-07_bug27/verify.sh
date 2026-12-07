#!/bin/bash
# verify.sh: bug #27 fix (hdl/ring_buffer_pipelined.v, doc/experiments/2026-12-07_bug27.md), default build. From the
# repository root, alone; do not edit hdl/, src/ or the tests while it runs.
#   P1 12 baseline cases, (1,1), Verilator, vs doc/perf/baseline_2026-11-18   expected: as after V1 (1 case changed,
#      32x3_f4_q32_dma32 +1, the 10-bit channel field); MNIST pools rows of 14 and 7 pixels (rings >= 3: unchanged)
#   T1 Table 3 (Verilator, 6 at a time, make -j 2) vs the V1 run doc/experiments/2026-12-06_v1_widths/t3_default
#      expected: identical 16
#   G1 full RTL regression (Icarus, 6 at a time): the 274 tests of V1 + test_pooling widths 4 / 2 (4) + test_glb_psum2
#      conv_pool_conv_x2_w8 (1) + test/cocotb_ring_buffer (8)   expected: 287 / 287
D=doc/experiments/2026-12-07_bug27
C=doc/experiments/2026-11-22_bug50_51/compare_profiles.py
export PATH=$PWD/venv/bin:$PATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
unset SPARSITY_EN IACT_SPARSITY_EN WGHT_SPARSITY_EN SPARSITY_RUNTIME_EN OPENEYE_LAYER_MODES OPENEYE_SIM \
      CHANNEL_CYCLE_WIDTH IACT_BUFFER_ADDR_WIDTH OPENEYE_LAYER_ONLY OPENEYE_RUN_TAG OPENEYE_LAYER_COUNT_ONLY \
      OPENEYE_ALLOW_UNSUPPORTED
log() { echo "$(date '+%F %T') $*" | tee -a $D/verify.log; }
changes() { sed -n '/^## Summary/,$p' "$1" | grep -c "^| [^|]* | [0-9,]* | [0-9,]* | [-+]"; }   # cases with a cycle change
regression() {  # regression <out dir>
    local out=$1; mkdir -p "$out"; : > "$out/ids.txt"
    for f in cocotb_fpga/test_conv_const cocotb_fpga/test_mnist_layers cocotb_fpga/test_gemm_layer \
             cocotb_fpga/test_pooling cocotb_fpga/test_nets cocotb_fpga/test_dense_chain cocotb_fpga/test_glb_psum2 \
             cocotb_fpga/test_int8_clamp cocotb_fpga/test_empty_pass cocotb_fpga/test_activation_rtl \
             cocotb_fpga/test_real_model cocotb_fpga/test_cluster_rows1 cocotb_fpga/test_quant_mantissa \
             cocotb_fpga/test_stride cocotb_fpga/test_dense_mode cocotb_fpga/test_bias_per_filter cocotb_fpga/test_bug49 \
             cocotb_fpga/test_dense_readout cocotb_fpga/test_cluster_columns1 cocotb_fpga/test_dense_input \
             cocotb_fpga/test_runtime_formats cocotb_fpga/test_channel_widths_rtl cocotb_fpga/test_layer_only \
             cocotb_ring_buffer/test_ring_buffer; do
        venv/bin/python -m pytest --collect-only -q -p no:cacheprovider test/$f.py | grep "::" >> "$out/ids.txt"
    done
    OPENEYE_SKIP_FC_WRITE_CHECK=1 xargs -P 6 -I{} sh -c \
        'r=$(timeout 7200 venv/bin/python -m pytest -q -p no:cacheprovider "{}" 2>&1 | tail -1); echo "{} $r"' \
        < "$out/ids.txt" > "$out/results.txt"
    echo "$(wc -l < "$out/ids.txt") run, $(grep -c ' passed' "$out/results.txt") passed, $(grep -vc ' passed' "$out/results.txt") other"
}
log "start at $(git log --oneline -1 | cut -c1-7) + working tree"
rm -rf $D/p1_default $D/t3_default
OPENEYE_SIM=verilator venv/bin/python tools/run_profile.py --jobs 4 --compare doc/perf/baseline_2026-11-18 \
    --clock-mhz 250 --save $D/p1_default > $D/P1_default.log 2>&1
log "P1_default: exit $? ($(grep -c '  PASS' $D/P1_default.log) PASS, $(grep -c '  FAIL' $D/P1_default.log) FAIL); cases with a cycle change: $(changes $D/P1_default.log)"
OPENEYE_SIM=verilator OPENEYE_SIM_JOBS=2 venv/bin/python tools/paper_table3.py --run --jobs 6 --save $D/t3_default \
    --report $D/t3_default.md > $D/T1_t3_default.log 2>&1
venv/bin/python $C doc/experiments/2026-12-06_v1_widths/t3_default $D/t3_default > $D/T1_t3_compare.txt 2>&1
log "T1 Table 3 default: $(grep -c PASS $D/t3_default/status.json) PASS; vs V1: $(grep identical $D/T1_t3_compare.txt)"
log "G1 regression default: $(regression $D/regression_default)"
log "done (Vivado: vivado27.sh, alone)"
