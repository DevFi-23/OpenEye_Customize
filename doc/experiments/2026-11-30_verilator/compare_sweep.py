"""compare_sweep.py <reference dir> <run dir> [...]: total cycles and every phase of each <case>.json against the
reference profiles (doc/perf/channels_zero_skip_2026-11-27); prints mismatches and a summary line per run dir."""
import glob, json, os, sys

ref = sys.argv[1]
for run in sys.argv[2:]:
    same = diff = missing = 0
    for path in sorted(glob.glob(os.path.join(ref, "*.json"))):
        name = os.path.basename(path)
        mine = os.path.join(run, name)
        if not os.path.exists(mine):
            missing += 1
            print(f"{run}: {name} missing")
            continue
        a, b = json.load(open(path)), json.load(open(mine))
        pa = {k: v["cycles"] for k, v in a["phases"].items()}
        pb = {k: v["cycles"] for k, v in b["phases"].items()}
        if a["total_cycles"] == b["total_cycles"] and pa == pb:
            same += 1
        else:
            diff += 1
            print(f"{run}: {name} total {a['total_cycles']} -> {b['total_cycles']}")
    print(f"{run}: {same} identical, {diff} different, {missing} missing")
