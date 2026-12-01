"""summarize.py <results_dir> [out.md]: tables of step S2.0 from the bubbles.json / profile.json of batch.py.

Per case:
  * check that the probe only observed: total cycles = the baseline profile, testbench verdict;
  * passes (empty passes), MAC beats, bubbles (cycles without a beat between the first and the last beat of a pass),
    bubbles as a share of the compute time of the passes (LOADING_1 entry -> WAIT_TO_SEND_PSUM entry);
  * startup (LOADING_1 entry -> first beat) and tail (last beat -> WAIT_TO_SEND_PSUM) distributions, gap lengths;
  * estimated saving of a block PE without bubbles: the passes of a cluster that start in the same cycle form a group;
    all its PEs must reach WAIT_TO_SEND_PSUM, so the group ends at max_i(wait_i) today and max_i(wait_i - bubbles_i)
    without bubbles; summed over the groups of a cluster, the largest cluster. An estimate: the real effect comes from the run with pe_b (step S2.5).
Per layer (cases with bubbles only): the same counts per layer of the network.
Writes <out.md> (default <results_dir>/../summary.md) and summary.json next to it."""
import json
import os
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, *[os.pardir] * 3))
PERF = os.path.join(REPO, "doc", "perf")


def baseline_of(name):
    suite, rest = name.split("_", 1)
    case, mode = rest.rsplit("_", 1)
    if suite in ("conv", "model"):
        d = "baseline_2026-11-18"
    elif suite == "relu":
        d = "paper_table3_2026-11-18_relu_sparse"
    else:
        d = "paper_table3_2026-11-18" + ("_dense" if mode == "d" else "")
    path = os.path.join(PERF, d, f"{case}.json")
    return (d, json.load(open(path))) if os.path.exists(path) else (d, None)


def hist(counter, top=4):
    items = sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))
    s = ", ".join(f"{k}: {v}" for k, v in items[:top])
    return s + (", ..." if len(items) > top else "")


def layer_of(start, layer_starts):
    idx = 0
    for i, ls in enumerate(layer_starts):
        if ls <= start:
            idx = i
    return idx


def analyse(name, d):
    passes = empty = beats = bubbles = compute = 0
    startup, tail, gaps = Counter(), Counter(), Counter()
    outside = open_end = 0
    per_layer = defaultdict(lambda: [0, 0, 0, 0])     # layer -> passes, beats, bubbles, compute
    clusters = defaultdict(list)                       # (cx, cy) -> list of pass lists
    for key, r in d["pes"].items():
        cx, cy, _, _ = (int(v) for v in key.split(","))
        clusters[(cx, cy)].append(r["passes"])
        for start, wait, b, n, e in r["passes"]:
            if e:
                empty += 1
                continue
            if n == 0:
                continue
            passes += 1
            beats += n
            bubbles += b
            compute += wait - start
            lay = per_layer[layer_of(start, d.get("layer_starts", []))]
            lay[0] += 1
            lay[1] += n
            lay[2] += b
            lay[3] += wait - start
        startup.update({int(k): v for k, v in r["startup"].items()})
        tail.update({int(k): v for k, v in r["tail"].items()})
        gaps.update({int(k): v for k, v in r["gaps"].items()})
        outside += r["beats_outside"]
        open_end += int(r["open_at_end"])
    # Passes of one cluster that start in the same cycle belong together (compute_i reaches all its PEs at once): the
    # group ends when its last PE reaches WAIT_TO_SEND_PSUM.
    savings, groups = defaultdict(int), defaultdict(list)
    for c, pe_passes in clusters.items():
        for plist in pe_passes:
            for start, wait, b, n, e in plist:
                if not e and n:
                    groups[(c, start)].append((wait, b))
    for (c, _), members in groups.items():
        savings[c] += max(w for w, _ in members) - max(w - b for w, b in members)
    return {"passes": passes, "empty": empty, "beats": beats, "bubbles": bubbles, "compute": compute,
            "startup": startup, "tail": tail, "gaps": gaps, "outside": outside, "open_end": open_end,
            "per_layer": dict(per_layer), "saving_max": max(savings.values()) if savings else 0,
            "groups": len(groups), "pes": len(d["pes"])}


def main():
    res = os.path.abspath(sys.argv[1])
    out_md = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(res), "summary.md")
    rows, layers, js = [], [], {}
    all_gaps, all_start, all_tail = Counter(), Counter(), Counter()
    order = {"model": 0, "conv": 1, "paper": 2, "relu": 3}
    names = sorted(os.listdir(res), key=lambda n: (n.endswith("_d"), order.get(n.split("_")[0], 9), n))
    for name in names:
        path = os.path.join(res, name)
        status = open(os.path.join(path, "status.txt")).read().strip() if os.path.exists(
            os.path.join(path, "status.txt")) else "missing"
        if not os.path.exists(os.path.join(path, "bubbles.json")):
            rows.append(f"| {name} | {status} | | | | | | | | | |")
            continue
        d = json.load(open(os.path.join(path, "bubbles.json")))
        prof = json.load(open(os.path.join(path, "profile.json"))) if os.path.exists(
            os.path.join(path, "profile.json")) else None
        bdir, base = baseline_of(name)
        total = prof["total_cycles"] if prof else None
        btotal = base["total_cycles"] if base else None
        same = "=" if total is not None and total == btotal else f"{total} vs {btotal}"
        a = analyse(name, d)
        all_gaps.update(a["gaps"])
        all_start.update(a["startup"])
        all_tail.update(a["tail"])
        share = 100.0 * a["bubbles"] / a["compute"] if a["compute"] else 0.0
        save_pct = 100.0 * a["saving_max"] / total if total else 0.0
        sanity = "" if not (a["outside"] or a["open_end"]) else \
            f" (beats outside {a['outside']}, open at end {a['open_end']})"
        rows.append(f"| {name} | {status.split(' (')[0]}{sanity} | {same} | {a['pes']} | {a['passes']} ({a['empty']}) | "
                    f"{a['beats']} | **{a['bubbles']}** | {share:.2f} % | {hist(a['startup'])} | {hist(a['tail'])} | "
                    f"{a['saving_max']} ({save_pct:.2f} %) |")
        js[name] = {"status": status, "total_cycles": total, "baseline_total": btotal, "baseline_dir": bdir,
                    "pes": a["pes"], "passes": a["passes"], "empty_passes": a["empty"], "beats": a["beats"],
                    "bubbles": a["bubbles"], "compute_cycles_in_passes": a["compute"],
                    "startup": dict(a["startup"]), "tail": dict(a["tail"]), "gaps": dict(a["gaps"]),
                    "est_saving_cycles": a["saving_max"],
                    "per_layer": {str(k): dict(zip(("passes", "beats", "bubbles", "compute"), v))
                                  for k, v in sorted(a["per_layer"].items())}}
        if a["bubbles"]:
            for k, (p, n, b, c) in sorted(a["per_layer"].items()):
                layers.append(f"| {name} | {k} | {p} | {n} | {b} | {100.0 * b / c if c else 0:.2f} % |")
    lines = [
        "| case | testbench | total cycles = baseline | PEs | passes (empty) | MAC beats | bubbles | bubbles / compute "
        "time of the passes | startup (cycles: passes) | tail (cycles: passes) | est. saving (share of total) |",
        "|---|---|---|---:|---:|---:|---:|---:|---|---|---:|"] + rows
    lines += ["", f"All cases: gap lengths {hist(all_gaps, 8)}; startup {hist(all_start, 6)}; tail {hist(all_tail, 6)}.",
              ""]
    if layers:
        lines += ["Per layer (cases with bubbles):", "",
                  "| case | layer | passes (all PEs) | MAC beats | bubbles | bubbles / compute time |",
                  "|---|---:|---:|---:|---:|---:|"] + layers
    with open(out_md, "w") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.splitext(out_md)[0] + ".json", "w") as f:
        json.dump(js, f, indent=1, sort_keys=True)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
