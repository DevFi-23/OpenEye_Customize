#!/bin/bash
# vivado_rerun.sh: the Vivado step of resume.sh, again. In resume.sh the cmd.exe line runs after `cd /mnt/c` and
# redirects into the relative path $D/vivado_<name>.log, which does not exist from /mnt/c: the redirection failed,
# cmd.exe never started, exit 1 for both builds (2026-12-05 15:06; the exports were fine). Here every repository path
# is absolute. Run alone (no simulation at the same time), from anywhere:
#   doc/experiments/2026-12-05_runtime_sparsity/vivado_rerun.sh
# Per build: export, place and route at 4 ns (synth_ooc.tcl ... impl), the PE detail reports (s26_detail.tcl), then
# the text reports into doc/synth/2026-12-05_route4ns_<tag>_zu7ev/ (checkpoints stay in C:/openeye_vivado/<name>/reports).
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
D=$ROOT/doc/experiments/2026-12-05_runtime_sparsity
DETAIL=$ROOT/doc/experiments/2026-12-01_s2_6_vivado/s26_detail.tcl
VIVADO='C:\App_download_by_Fi\Xilinx\Vivado\2024.2\bin\vivado.bat'
cd "$ROOT" || exit 1
export PATH=$ROOT/venv/bin:$PATH
unset SPARSITY_EN IACT_SPARSITY_EN WGHT_SPARSITY_EN SPARSITY_RUNTIME_EN OPENEYE_LAYER_MODES OPENEYE_SIM
log() { echo "$(date '+%F %T') $*" | tee -a "$D/verify.log"; }

win() {  # win <name> <vivado arguments>: Vivado batch in C:\openeye_vivado\<name>, output appended to vivado_run.log there
    local name=$1; shift
    (cd /mnt/c && cmd.exe /c "cd /d C:\\openeye_vivado\\$name && $VIVADO -mode batch $*") \
        >> "/mnt/c/openeye_vivado/$name/vivado_run.log" 2>&1 < /dev/null
}

run() {  # run <name> <tag> <--set ...>
    local name=$1 tag=$2; shift 2
    local w=/mnt/c/openeye_vivado/$name out=$ROOT/doc/synth/2026-12-05_route4ns_${tag}_zu7ev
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

log "vivado_rerun at $(git log --oneline -1 | cut -c1-7) + working tree"
run rt_2026-12-05 runtime --set SPARSITY_RUNTIME_EN=1
run fixed01_2026-12-05 fixed01 --set IACT_SPARSITY_EN=0 --set WGHT_SPARSITY_EN=1
python doc/experiments/2026-12-01_s2_6_vivado/compare.py peb11=doc/synth/2026-12-01_route4ns_peb_zu7ev \
    mixed10=doc/synth/2026-12-02_route4ns_mixed_zu7ev dense00=doc/synth/2026-12-02_route4ns_dense_peb_zu7ev \
    fixed01=doc/synth/2026-12-05_route4ns_fixed01_zu7ev runtime=doc/synth/2026-12-05_route4ns_runtime_zu7ev \
    > "$D/vivado_compare.md" 2>&1
log "vivado done (compare: vivado_compare.md)"
