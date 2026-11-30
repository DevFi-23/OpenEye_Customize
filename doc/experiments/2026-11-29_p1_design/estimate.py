"""estimate.py: upper-bound estimate of the P1 proposals of doc/experiments/2026-11-29_p1_design.md from measured
profiles (no RTL run). For each network (sparse profile + dense-hardware profile of the same data):
  P1        = sparse total - sum(load_wght sparse) + sum(load_wght dense HW)   (step 1/2 method: 8-bit weight transfer)
  prefetch  = sparse total - hidden(load_wght sparse)                          (weights of the next weighted layer
                                                                              loaded while the current one computes)
  P1+pref.  = P1 - hidden(load_wght dense HW)
hidden(): the load of weighted layer j hides behind the non-load work (everything except load_config / load_iact /
load_wght / load_bias / load_quant) of the layers from the previous weighted layer up to j-1, at most its own size.
The first weighted layer is never hidden. Assumes the weight buffer holds two layers (Python checks it per network)
and that the DMA has no other traffic during compute (true for the on-chip chained layers measured here)."""
import glob, json, os, sys

LOADS = ("load_config", "load_iact", "load_wght", "load_bias", "load_quant")


def ph(layer, name):
    return layer.get("phases", {}).get(name, {}).get("cycles", 0)


def hidden(layers, loads):
    idx = [i for i, load in enumerate(loads) if load > 0]
    total = 0
    for a, b in zip(idx, idx[1:]):
        window = sum(layers[i]["total_cycles"] - sum(ph(layers[i], k) for k in LOADS) for i in range(a, b))
        total += min(loads[b], window)
    return total


def row(sparse_path, dense_path):
    s, d = json.load(open(sparse_path)), json.load(open(dense_path))
    tot = s["total_cycles"]
    l12 = [ph(L, "load_wght") for L in s["layers"]]
    l8 = [ph(L, "load_wght") for L in d["layers"]]
    p1 = tot - sum(l12) + sum(l8)
    return tot, sum(l12), tot - hidden(s["layers"], l12), p1, p1 - hidden(s["layers"], l8)


SETS = [("doc/perf/act_same_weights_2026-11-26", "doc/perf/act_same_weights_2026-11-26", "*_img0_sparse.json"),
        ("doc/perf/paper_table3_2026-11-18_relu_sparse", "doc/perf/paper_table3_2026-11-18_dense", "paper_*.json"),
        ("doc/perf/paper_table3_2026-11-18", "doc/perf/paper_table3_2026-11-18_dense", "paper_*.json")]
if __name__ == "__main__":
    os.chdir(sys.argv[1] if len(sys.argv) > 1 else ".")
    print("| Network | sparse today | load_wght share | P1 | prefetch | P1 + prefetch |")
    print("|---|---:|---:|---:|---:|---:|")
    for sdir, ddir, pat in SETS:
        for f in sorted(glob.glob(os.path.join(sdir, pat))):
            dpath = os.path.join(ddir, os.path.basename(f).replace("_sparse.json", "_dense.json"))
            if not os.path.exists(dpath):
                continue
            tot, lw, pf, p1, both = row(f, dpath)
            pc = lambda x: f"{100.0 * (x - tot) / tot:+.1f} %"
            tag = os.path.basename(sdir) + "/" + os.path.basename(f).replace(".json", "")
            print(f"| {tag} | {tot:,} | {100.0 * lw / tot:.1f} % | {pc(p1)} | {pc(pf)} | {pc(both)} |")
