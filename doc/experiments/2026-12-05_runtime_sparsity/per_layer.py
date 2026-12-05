#!/usr/bin/env python3
"""Cycles of every layer of the 12 profiler cases under each layer format code, from the saved profiles, and the best
code per layer (what a per-layer policy on the runtime build could reach).

  venv/bin/python doc/experiments/2026-12-05_runtime_sparsity/per_layer.py > doc/experiments/2026-12-05_runtime_sparsity/per_layer.txt

Sources (runtime build: every layer the same code; R1 / R2 of verify.sh showed 11 and 10 equal to the fixed builds):
  11  doc/perf/baseline_2026-11-18        10  doc/perf/baseline_2026-12-02_mixed
  01  doc/perf/baseline_2026-12-05_rt01   00  doc/perf/baseline_2026-12-05_rt00
Per-layer cycles depend a little on the neighbours (a layer's start overlaps the previous readout), so the "best per
layer" total is an estimate; a run with the chosen mixed policy gives the real number.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
SOURCES = {"11": "doc/perf/baseline_2026-11-18", "10": "doc/perf/baseline_2026-12-02_mixed",
           "01": "doc/perf/baseline_2026-12-05_rt01", "00": "doc/perf/baseline_2026-12-05_rt00"}


def load(code, case):
    path = os.path.join(ROOT, SOURCES[code], case + ".json")
    if not os.path.exists(path):
        return None
    return json.load(open(path))


def main():
    cases = sorted(f[:-5] for f in os.listdir(os.path.join(ROOT, SOURCES["11"])) if f.endswith(".json"))
    codes = [c for c in SOURCES if os.path.isdir(os.path.join(ROOT, SOURCES[c]))]
    grand = {c: 0 for c in codes}
    grand_best = 0
    for case in cases:
        prof = {c: load(c, case) for c in codes}
        prof = {c: p for c, p in prof.items() if p is not None}
        if len(prof) < len(codes):
            print(f"{case}: missing {sorted(set(codes) - set(prof))}")
            continue
        print(f"## {case}")
        print("| layer | in zeros | w zeros | " + " | ".join(codes) + " | best |")
        print("|---|---:|---:|" + "---:|" * len(codes) + "---|")
        ref = prof["11"]
        best_total = 0
        for n, layer in enumerate(ref["layers"]):
            info = layer["info"]
            row = {c: prof[c]["layers"][n]["total_cycles"] for c in codes}
            pe = info["name"] != "Pooling"
            best = min(row, key=row.get) if pe else "-"
            best_total += row[best] if pe else row["11"]
            # the older snapshots lack the weight / input counts: take them from any profile that has them
            infos = [prof[c]["layers"][n]["info"] for c in codes]
            inp = next((i["input"] for i in infos if i.get("input")), {})
            w = next((i["weights"] for i in infos if i.get("weights")), {})
            zin = "%d %%" % round(100 * inp["zeros"] / inp["values"]) if inp.get("values") else "-"
            zw = "%d %%" % round(100 * w["zeros"] / w["values"]) if w.get("values") else "-"
            print(f"| {n} {info['name']} {info.get('iact_size_x')}x{info.get('iact_size_y')}x{info.get('channels')}"
                  f"->{info.get('filters')} | {zin} | {zw} | " + " | ".join(str(row[c]) for c in codes) + f" | {best} |")
        totals = {c: prof[c]["total_cycles"] for c in codes}
        for c in codes:
            grand[c] += totals[c]
        grand_best += best_total
        print("| **total** | | | " + " | ".join(str(totals[c]) for c in codes)
              + f" | per-layer best ~{best_total} |\n")
    print("## all cases")
    print(" ".join(f"{c}: {grand[c]}" for c in codes) + f"  per-layer best ~{grand_best}")


if __name__ == "__main__":
    sys.exit(main())
