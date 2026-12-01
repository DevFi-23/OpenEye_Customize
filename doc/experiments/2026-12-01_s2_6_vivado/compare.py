"""compare.py <label>=<report dir> ...: step S2.6, Vivado results of pe_b against PE.v.

Each report dir holds the text reports of one run of tools/export_vivado.py's synth_ooc.tcl (utilization.txt,
utilization_hier.txt, utilization_route.txt, timing_summary.txt, timing_summary_route.txt, openeye_result.txt) and
optionally vivado_run.log (warning counts). Prints a markdown table: totals post-synthesis / post-route, WNS, warnings,
and the 48 PEs (instances "...pe" of the post-synthesis hierarchy: sum, per PE mean / min / max) with the rest of the
design (total minus PEs). From the repository root:
  venv/bin/python doc/experiments/2026-12-01_s2_6_vivado/compare.py fix51=doc/synth/2026-11-22_route4ns_fix51_zu7ev ..."""
import os
import re
import sys

HIER_COLS = ("total", "logic", "lutram", "srl", "ff", "ramb36", "ramb18", "uram", "dsp")


def util_value(path, name):
    if not os.path.exists(path):
        return None
    for line in open(path, errors="replace"):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells and cells[0] == name and len(cells) > 1:
            try:
                return float(cells[1]) if "." in cells[1] else int(cells[1])
            except ValueError:
                pass
    return None


def wns(path):
    if not os.path.exists(path):
        return None
    lines = open(path, errors="replace").read().splitlines()
    for i, line in enumerate(lines):
        if line.strip().startswith("WNS(ns)"):
            return float(lines[i + 2].split()[0])
    return None


def pes(path):
    rows = []
    for line in open(path, errors="replace"):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 11 and re.search(r"\.pe$", cells[0]):
            rows.append(dict(zip(HIER_COLS, map(int, cells[2:]))))
    return rows


def warnings(path):
    if not os.path.exists(path):
        return None, None
    text = open(path, errors="replace").read()
    return len(re.findall(r"^WARNING:", text, re.M)), len(re.findall(r"^CRITICAL WARNING:", text, re.M))


def main():
    runs = [a.split("=", 1) for a in sys.argv[1:]]
    data = {}
    for label, d in runs:
        pe_rows = pes(os.path.join(d, "utilization_hier.txt"))
        synth = {k: util_value(os.path.join(d, "utilization.txt"), n) for k, n in
                 (("lut", "CLB LUTs*"), ("ff", "CLB Registers"), ("bram", "Block RAM Tile"), ("uram", "URAM"),
                  ("dsp", "DSPs"))}
        if synth["lut"] is None:
            synth["lut"] = util_value(os.path.join(d, "utilization.txt"), "CLB LUTs")
        route = {k: util_value(os.path.join(d, "utilization_route.txt"), n) for k, n in
                 (("lut", "CLB LUTs"), ("lutram", "LUT as Memory"), ("ff", "CLB Registers"), ("carry", "CARRY8"),
                  ("bram", "Block RAM Tile"), ("uram", "URAM"), ("dsp", "DSPs"))}
        w, cw = warnings(os.path.join(d, "vivado_run.log"))
        if w is None:                                    # the committed folders keep only the warning lines
            w, cw = warnings(os.path.join(d, "vivado_warnings.txt"))
        data[label] = {"pe": pe_rows, "synth": synth, "route": route, "wns_s": wns(os.path.join(d, "timing_summary.txt")),
                       "wns_r": wns(os.path.join(d, "timing_summary_route.txt")), "warn": w, "crit": cw}
    labels = [l for l, _ in runs]
    print("| | " + " | ".join(labels) + " |")
    print("|---|" + "---:|" * len(labels))

    def row(name, fn):
        print(f"| {name} | " + " | ".join(fn(data[l]) for l in labels) + " |")

    fmt = lambda v: "-" if v is None else (f"{v:,}" if isinstance(v, int) else f"{v}")
    row("WNS post-synthesis / post-route (ns, 4 ns clock)", lambda x: f"{fmt(x['wns_s'])} / {fmt(x['wns_r'])}")
    row("CLB LUT post-synthesis / post-route", lambda x: f"{fmt(x['synth']['lut'])} / {fmt(x['route']['lut'])}")
    row("of which LUT as memory (post-route)", lambda x: fmt(x["route"]["lutram"]))
    row("FF post-synthesis / post-route", lambda x: f"{fmt(x['synth']['ff'])} / {fmt(x['route']['ff'])}")
    row("CARRY8 (post-route)", lambda x: fmt(x["route"]["carry"]))
    row("Block RAM tile / URAM / DSP (post-route)",
        lambda x: f"{fmt(x['route']['bram'])} / {fmt(x['route']['uram'])} / {fmt(x['route']['dsp'])}")
    row("WARNING / CRITICAL WARNING", lambda x: f"{fmt(x['warn'])} / {fmt(x['crit'])}")
    for col, name in (("total", "LUT"), ("lutram", "LUTRAM"), ("ff", "FF"), ("ramb18", "RAMB18"), ("ramb36", "RAMB36")):
        row(f"48 PEs post-synthesis: {name} sum (per PE mean, min-max)",
            lambda x, c=col: "-" if not x["pe"] else
            f"{sum(r[c] for r in x['pe']):,} ({sum(r[c] for r in x['pe']) / len(x['pe']):.0f}, "
            f"{min(r[c] for r in x['pe'])}-{max(r[c] for r in x['pe'])})")
    row("rest of the design post-synthesis: LUT / FF",
        lambda x: "-" if not x["pe"] or x["synth"]["lut"] is None else
        f"{x['synth']['lut'] - sum(r['total'] for r in x['pe']):,} / {x['synth']['ff'] - sum(r['ff'] for r in x['pe']):,}")
    row("PE instances found", lambda x: str(len(x["pe"])))


if __name__ == "__main__":
    main()
