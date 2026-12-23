#!/bin/bash
# D9 (doc/experiments/2026-12-21_nm0_p1.md section 10): the RTL with the new default, OPENEYE_WGHT_BLOCK unset = longest.
# From the repository root, alone (nothing else simulating); do not edit hdl/, src/ or the tests while it runs:
#   bash doc/experiments/2026-12-21_nm0_p1/d9_rtl.sh [step ...]          (default: vgg z95 z100)
#   vgg    VGG16-narrow, image 0, Verilator, profiler: flag unset on base, nm50_ft, nm25_sr (must equal the flag-on
#          profiles of P1.5, p15_rtl/<name>_on_0.json) and on w90_ft, w95_ft (90 / 95 % zero weights, shorter blocks
#          than P1.5 ran); w95_ft with OPENEYE_WGHT_BLOCK=dense for the cycles
#   z95    the conv tests below, Icarus, flag unset, 95 % of every conv's weights zero (OPENEYE_WGHT_ZERO_FRACTION)
#   z100   the same with every conv weight zero: the shortest block, one word per column
# Output: d9_rtl_log.txt; d9_rtl/<name>_<flag>.json + .blocks.txt; d9_<step>_results.txt + _blocks.txt.
cd "$(dirname "$0")/../../.."
D=doc/experiments/2026-12-21_nm0_p1
O=$D/d9_rtl; V=doc/demo_notebooks
mkdir -p $O
export PATH=$PWD/venv/bin:$PATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
for v in $(env | grep -oE '^(OPENEYE_[A-Z0-9_]*|[A-Z]*_?SPARSITY[A-Z_]*|CHANNEL_CYCLE_WIDTH|IACT_BUFFER_ADDR_WIDTH)'); do unset $v; done
log() { echo "$(date '+%F %T') $*" | tee -a $D/d9_rtl_log.txt; }
vgg() {  # vgg <name> <checkpoint> <default|dense>
    local name=$1_$3 tag=_d9_$1_$3 start=$(date +%s) rc dir
    [ $3 = dense ] && export OPENEYE_WGHT_BLOCK=dense
    OPENEYE_SIM=verilator OPENEYE_PROFILE=1 OPENEYE_RUN_TAG=$tag OPENEYE_VGG16_CHECKPOINT=$2 timeout 5400 \
        python -m pytest -q -p no:cacheprovider "test/cocotb_fpga/test_real_model.py::test_real_vgg16_narrow[0]" \
        > test/.temp/rtl$tag.log 2>&1
    rc=$?
    dir=test/.temp/test_cocotb_fpga_test_real_model.py_test_real_vgg16_narrow_0_$tag
    grep -ho "layer [0-9]*: weight block [0-9]* of [0-9]* words.*" $dir/cocotb_sim.log > $O/$name.blocks.txt
    [ $rc = 0 ] && cp $dir/profile.json $O/$name.json
    log "vgg $name: rc $rc, $(grep -ho 'DUT class [0-9]*' $dir/cocotb_sim.log | tail -1), $(grep -o '"total_cycles": [0-9]*' $O/$name.json | head -1), blocks $(grep -oE 'block [0-9]+' $O/$name.blocks.txt | cut -c7- | tr '\n' ' ')($(( $(date +%s) - start )) s)"
}
subset() {  # subset <step> <fraction>
    local ids=$D/d9_ids.txt out=$D/d9_$1 start=$(date +%s)
    { for f in stride cluster_rows1 cluster_columns1 glb_psum2 empty_pass quant_mantissa nets int8_clamp; do
          python -m pytest --collect-only -q -p no:cacheprovider test/cocotb_fpga/test_$f.py | grep "::"; done
      python -m pytest --collect-only -q -p no:cacheprovider test/cocotb_fpga/test_conv_const.py | grep "::" | awk 'NR % 3 == 1'
    } > $ids
    export OPENEYE_WGHT_ZERO_FRACTION=$2 OPENEYE_RUN_TAG=_d9_$1
    xargs -P 6 -I{} sh -c 'r=$(timeout 7200 python -m pytest -q -p no:cacheprovider "{}" 2>&1 | tail -1); echo "{} $r"' \
        < $ids > ${out}_results.txt
    find test/.temp -maxdepth 2 -path "*_d9_$1*" -name cocotb_sim.log -print0 \
        | xargs -0 grep -HoE "layer [0-9]+: weight block [0-9]+ of [0-9]+ words" \
        | sed 's|^test/.temp/||; s|/cocotb_sim.log:| |' | sort > ${out}_blocks.txt
    log "$1: $(wc -l < $ids) run, $(grep -c ' passed' ${out}_results.txt) passed, $(grep -c ' skipped' ${out}_results.txt) skipped, $(grep -vcE ' passed| skipped' ${out}_results.txt) other; $(wc -l < ${out}_blocks.txt) weight block lines, $(awk '$(NF-3) < $(NF-1)' ${out}_blocks.txt | wc -l) shorter than dense ($(( $(date +%s) - start )) s)"
}
log "start at $(git log --oneline -1 | cut -c1-7) + working tree, steps: ${*:-vgg z95 z100}"
for step in ${*:-vgg z95 z100}; do
    case $step in
    vgg)
        vgg nm50_ft $V/vgg16_narrow_nm0/nm50_ft.pth default & sleep 20
        vgg nm25_sr $V/vgg16_narrow_nm0/nm25_sr.pth default & sleep 5
        vgg base $V/cifar10_vgg16_narrow_model.pth default & sleep 5
        vgg w90_ft $V/vgg16_narrow_sparsity/w90_ft.pth default & sleep 5
        vgg w95_ft $V/vgg16_narrow_sparsity/w95_ft.pth default & sleep 5
        vgg w95_ft $V/vgg16_narrow_sparsity/w95_ft.pth dense &
        wait;;
    z95) (subset z95 0.95);;
    z100) (subset z100 1.0);;
    *) log "unknown step $step";;
    esac
done
log "done"
