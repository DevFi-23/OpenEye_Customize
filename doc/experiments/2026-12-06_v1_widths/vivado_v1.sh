#!/bin/bash
# vivado_v1.sh: step V1 (doc/experiments/2026-12-06_v1_widths.md) on Vivado, ZU7EV, 4 ns, place and route:
#   v1      the default build after V1 (channel counters 10 bit), against the default build of 2026-12-01 (pe_b, (1,1))
#   v1_ia14 the same with IACT_BUFFER_ADDR_WIDTH=14 (iact buffer of every cluster 2^14 words: the BRAM cost of B2)
# Run alone (no simulation at the same time), from anywhere. Same flow as 2026-12-05_runtime_sparsity/vivado_rerun.sh:
# export, synth_ooc.tcl ... impl, s26_detail.tcl, text reports into doc/synth/2026-12-06_route4ns_<tag>_zu7ev/.
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
D=$ROOT/doc/experiments/2026-12-06_v1_widths
DETAIL=$ROOT/doc/experiments/2026-12-01_s2_6_vivado/s26_detail.tcl
VIVADO='C:\App_download_by_Fi\Xilinx\Vivado\2024.2\bin\vivado.bat'
cd "$ROOT" || exit 1
export PATH=$ROOT/venv/bin:$PATH
unset SPARSITY_EN IACT_SPARSITY_EN WGHT_SPARSITY_EN SPARSITY_RUNTIME_EN OPENEYE_LAYER_MODES OPENEYE_SIM \
      CHANNEL_CYCLE_WIDTH IACT_BUFFER_ADDR_WIDTH
log() { echo "$(date '+%F %T') $*" | tee -a "$D/verify.log"; }

win() {  # win <name> <vivado arguments>: Vivado batch in C:\openeye_vivado\<name>, output appended to vivado_run.log there
    local name=$1; shift
    (cd /mnt/c && cmd.exe /c "cd /d C:\\openeye_vivado\\$name && $VIVADO -mode batch $*") \
        >> "/mnt/c/openeye_vivado/$name/vivado_run.log" 2>&1 < /dev/null
}

run() {  # run <name> <tag> <--set ...>
    local name=$1 tag=$2; shift 2
    local w=/mnt/c/openeye_vivado/$name out=$ROOT/doc/synth/2026-12-06_route4ns_${tag}_zu7ev
    rm -rf "$w"
    python tools/export_vivado.py --clock-ns 4 --name "$name" --out /mnt/c/openeye_vivado "$@" > "$D/vivado_$name.log" 2>&1
    local e=$?
    if [ $e -ne 0 ]; then log "V $name: export exit $e"; return; fi
    cp "$DETAIL" "$w/"
    local t0=$(date +%s)
    win "$name" "-source synth_ooc.tcl -tclargs xczu7ev-ffvc1156-2-e 4 impl"
    e=$?
    win "$name" "-source s26_detail.tcl"
    mkdir -p "$out"
    cp "$w"/config.json "$out/"
    for f in utilization.txt utilization_hier.txt utilization_route.txt timing_summary.txt timing_summary_route.txt \
             timing_paths.txt pe00_hier.txt pe_paths_route.txt; do
        [ -f "$w/reports/$f" ] && cp "$w/reports/$f" "$out/"
    done
    grep -a "^OPENEYE_RESULT" "$w/vivado_run.log" > "$out/openeye_result.txt"
    grep -aE "^(ERROR|CRITICAL WARNING|WARNING)" "$w/vivado_run.log" \
        | sed -E "s#[A-Za-z]:[/\\\\]openeye_vivado[/\\\\]$name[/\\\\]##g; s#/mnt/c/openeye_vivado/$name/##g" \
        > "$out/vivado_warnings.txt"
    log "V $name: exit $e, $(( ($(date +%s) - t0) / 60 )) min, $(grep -c '^CRITICAL WARNING' "$out/vivado_warnings.txt") critical," \
        "$(grep -c '^ERROR' "$out/vivado_warnings.txt") errors; $(tr '\n' ' ' < "$out/openeye_result.txt")"
}

log "vivado_v1 at $(git log --oneline -1 | cut -c1-7) + working tree"
run v1_2026-12-06 v1
run v1ia14_2026-12-06 v1_ia14 --set IACT_BUFFER_ADDR_WIDTH=14
python doc/experiments/2026-12-01_s2_6_vivado/compare.py peb11=doc/synth/2026-12-01_route4ns_peb_zu7ev \
    v1=doc/synth/2026-12-06_route4ns_v1_zu7ev v1_ia14=doc/synth/2026-12-06_route4ns_v1_ia14_zu7ev \
    > "$D/vivado_compare.md" 2>&1
log "vivado done (compare: vivado_compare.md)"
