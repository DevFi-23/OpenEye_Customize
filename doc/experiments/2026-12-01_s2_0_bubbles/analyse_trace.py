"""analyse_trace.py: the traced passes of trace_probe.py (PE 0,0,0,1 of Table 3 cr8_x4_y3, sparse, layer 4) next to their
bubble count from bubbles.json. The weight columns are read from the sparse FSM registers (wght_data_start,
wght_data_end) during CALCULATING; a column is one [start, end) range, its length in words. Prints one line per pass.
From the repository root: venv/bin/python doc/experiments/2026-12-01_s2_0_bubbles/analyse_trace.py"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CASE = "paper_paper_cr8_x4_y3_s"
d = json.load(open(os.path.join(HERE, "trace", CASE, "trace.json")))
passes = json.load(open(os.path.join(HERE, "results", CASE, "bubbles.json")))["pes"]["0,0,0,1"]["passes"]
info = {p[0]: p for p in passes}
C = {c: i for i, c in enumerate(d["columns"])}
for s in sorted((k for k in d if k != "columns"), key=int):
    rows, p = d[s], info[int(s)]
    cols = []
    for r in rows:
        if r[C["state"]] != 6:
            continue
        se = (r[C["wght_data_start"]], r[C["wght_data_end"]])
        if not cols or cols[-1] != se:
            cols.append(se)
    lens = [e - st for st, e in cols]
    idle = [r[0] for r in rows if r[C["state"]] == 6 and r[C["valid"]] == 0]
    one_not_last = sum(1 for n in lens[:-1] if n == 1)
    print(f"pass {s}: beats {p[3]}, bubbles {p[2]} | column lengths (words) {lens} | "
          f"1-word columns before the last: {one_not_last} | idle CALCULATING cycles at {idle}")
