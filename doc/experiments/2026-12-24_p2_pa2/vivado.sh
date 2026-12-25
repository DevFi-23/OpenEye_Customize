#!/bin/bash
# N:M0 P2 stage 2 (PA2): place and route with PASS_OVERLAP = 2, ZU7EV, 4 ns; the flow and reports of
# doc/synth/2026-12-07_route4ns_bug27_zu7ev (the reference). Run alone, about 40 minutes. From the repository root:
#   bash doc/experiments/2026-12-24_p2_pa2/vivado.sh [PASS_OVERLAP value, default 2]
ROOT=/home/truongphi/OpenEye_orig
PO=${1:-2}
NAME=p2_pa2_po$PO
OUT=$ROOT/doc/synth/2026-12-24_route4ns_pa2_po${PO}_zu7ev
LOG=$ROOT/doc/experiments/2026-12-24_p2_pa2/vivado_po$PO.log
DETAIL=$ROOT/doc/experiments/2026-12-01_s2_6_vivado/s26_detail.tcl
VIVADO='C:\App_download_by_Fi\Xilinx\Vivado\2024.2\bin\vivado.bat'
cd "$ROOT" || exit 1
export PATH=$ROOT/venv/bin:$PATH
unset SPARSITY_EN IACT_SPARSITY_EN WGHT_SPARSITY_EN SPARSITY_RUNTIME_EN OPENEYE_LAYER_MODES OPENEYE_SIM \
      CHANNEL_CYCLE_WIDTH IACT_BUFFER_ADDR_WIDTH PASS_OVERLAP
log() { echo "$(date '+%F %T') $*" | tee -a "$LOG"; }
win() {
    (cd /mnt/c && cmd.exe /c "cd /d C:\\openeye_vivado\\$NAME && $VIVADO -mode batch $*") \
        >> "/mnt/c/openeye_vivado/$NAME/vivado_run.log" 2>&1 < /dev/null
}
W=/mnt/c/openeye_vivado/$NAME
[ -e "$W" ] && { log "$W exists, remove it first"; exit 1; }
log "export at $(git log --oneline -1 | cut -c1-7) + working tree, PASS_OVERLAP=$PO"
python tools/export_vivado.py --clock-ns 4 --name "$NAME" --set PASS_OVERLAP=$PO --out /mnt/c/openeye_vivado >> "$LOG" 2>&1 \
    || { log "export failed"; exit 1; }
grep -h "PASS_OVERLAP" "$W"/rtl/parameters*.vh "$W"/config.json 2>/dev/null | head -3 | tee -a "$LOG"
cp "$DETAIL" "$W/"
t0=$(date +%s)
log "synth+impl start"
win "-source synth_ooc.tcl -tclargs xczu7ev-ffvc1156-2-e 4 impl"
e=$?
log "synth+impl exit $e, $(( ($(date +%s) - t0) / 60 )) min"
win "-source s26_detail.tcl"
mkdir -p "$OUT"
cp "$W"/config.json "$OUT/"
for f in utilization.txt utilization_hier.txt utilization_route.txt timing_summary.txt timing_summary_route.txt \
         timing_paths.txt pe00_hier.txt pe_paths_route.txt; do
    [ -f "$W/reports/$f" ] && cp "$W/reports/$f" "$OUT/"
done
grep -a "^OPENEYE_RESULT" "$W/vivado_run.log" > "$OUT/openeye_result.txt"
grep -aE "^(ERROR|CRITICAL WARNING|WARNING)" "$W/vivado_run.log" \
    | sed -E "s#[A-Za-z]:[/\\\\]openeye_vivado[/\\\\]$NAME[/\\\\]##g; s#/mnt/c/openeye_vivado/$NAME/##g" \
    > "$OUT/vivado_warnings.txt"
log "done: $(grep -c '^CRITICAL WARNING' "$OUT/vivado_warnings.txt") critical, $(grep -c '^ERROR' "$OUT/vivado_warnings.txt") errors; $(tr '\n' ' ' < "$OUT/openeye_result.txt")"
python doc/experiments/2026-12-01_s2_6_vivado/compare.py bug27=doc/synth/2026-12-07_route4ns_bug27_zu7ev \
    pa1=doc/synth/2026-12-23_route4ns_pa1_po1_zu7ev pa2=$OUT > "$OUT/compare_vs_2026-12-07.md" 2>&1
log "compare written"
