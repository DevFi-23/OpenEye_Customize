#!/bin/bash
# Vivado run for the hdl/README.md task (2026-12-12): default build of dev HEAD (RTL = 71e44a5, unchanged since),
# ZU7EV, 4 ns, place and route; same flow as doc/experiments/2026-12-07_bug27/vivado27.sh.
ROOT=/home/truongphi/OpenEye_orig
NAME=head_2026-12-12
OUT=$ROOT/doc/synth/2026-12-12_route4ns_head_zu7ev
LOG=/tmp/claude-1000/-home-truongphi-OpenEye-orig/e4887404-49dd-451a-aec2-b81989edc009/scratchpad/vivado_readme.log
DETAIL=$ROOT/doc/experiments/2026-12-01_s2_6_vivado/s26_detail.tcl
VIVADO='C:\App_download_by_Fi\Xilinx\Vivado\2024.2\bin\vivado.bat'
cd "$ROOT" || exit 1
export PATH=$ROOT/venv/bin:$PATH
unset SPARSITY_EN IACT_SPARSITY_EN WGHT_SPARSITY_EN SPARSITY_RUNTIME_EN OPENEYE_LAYER_MODES OPENEYE_SIM \
      CHANNEL_CYCLE_WIDTH IACT_BUFFER_ADDR_WIDTH
log() { echo "$(date '+%F %T') $*" | tee -a "$LOG"; }
win() {
    (cd /mnt/c && cmd.exe /c "cd /d C:\\openeye_vivado\\$NAME && $VIVADO -mode batch $*") \
        >> "/mnt/c/openeye_vivado/$NAME/vivado_run.log" 2>&1 < /dev/null
}
W=/mnt/c/openeye_vivado/$NAME
rm -rf "$W"
log "export at $(git log --oneline -1 | cut -c1-7)"
python tools/export_vivado.py --clock-ns 4 --name "$NAME" --out /mnt/c/openeye_vivado >> "$LOG" 2>&1 || { log "export failed"; exit 1; }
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
    head=$OUT > "$OUT/compare_vs_2026-12-07.md" 2>&1
log "compare written"
