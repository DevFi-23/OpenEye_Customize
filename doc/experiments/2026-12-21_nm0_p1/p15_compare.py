"""N:M0 P1.5: G1b and the profile comparisons of the RTL runs (p15_rtl/<name>_<flag>_<image>.json, profile.json of
the profiler). G1b: base flag on = flag off, every layer and phase, images 0 and 1; and = the run of
doc/experiments/2026-12-11_act_round (rtl/vgg_11_<image>.json, same RTL, flag not there yet). Also lists, per run,
the total and the load_wght / compute cycles of conv 0 and of conv 1-12 (conv = Convolution2D layers in order).
From the repository root: python3 doc/experiments/2026-12-21_nm0_p1/p15_compare.py"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
R = os.path.join(HERE, "p15_rtl")
OLD = os.path.join(HERE, os.pardir, "2026-12-11_act_round", "rtl")


def load(path):
    with open(path) as f:
        return json.load(f)


def flat(p):
    """{(layer index, phase): cycles} and the totals, comparable between runs (the config differs only by name)."""
    out = {("total", ""): p["total_cycles"]}
    for l in p["layers"]:
        out[(l["index"], "total")] = l["total_cycles"]
        out[(l["index"], "start")] = l["start_cycle"]
        out[(l["index"], "activation")] = l.get("activation_cycles")
        for ph, v in l["phases"].items():
            out[(l["index"], ph)] = v
    for ph, v in p["phases"].items():
        out[("all", ph)] = v
    return out


def diff(a, b):
    fa, fb = flat(a), flat(b)
    return [(k, fa.get(k), fb.get(k)) for k in sorted(set(fa) | set(fb), key=str) if fa.get(k) != fb.get(k)]


bad = []
for img in (0, 1):
    on, off = load(os.path.join(R, f"base_on_{img}.json")), load(os.path.join(R, f"base_off_{img}.json"))
    old = load(os.path.join(OLD, f"vgg_11_{img}.json"))
    for name, a, b in ((f"base image {img}: on vs off", on, off), (f"base image {img}: off vs 2026-12-11", off, old)):
        d = diff(a, b)
        print(f"{name}: {len(flat(a))} values, {len(d)} differ" + (f": {d[:5]}" if d else ""))
        bad += d

PH = ["load_wght", "compute", "convert_iact", "writeback", "pooling"]
print("\nrun (image 0, 1)    total  " + "  ".join(f"{ph:>12s}" for ph in PH) + "   conv0 load_wght  conv1-12 load_wght  blocks conv0 / conv1-12")
for f in sorted(os.listdir(R)):
    if not f.endswith(".json"):
        continue
    p = load(os.path.join(R, f))
    convs = [l for l in p["layers"] if l["info"]["name"] == "Convolution2D"]
    lw = [l["phases"]["load_wght"]["cycles"] for l in convs]
    blocks = open(os.path.join(R, f[:-5] + ".blocks.txt")).read().split("\n")
    b = sorted({line.split("block ")[1].split(" words")[0] for line in blocks[1:] if line})
    b0 = blocks[0].split("block ")[1].split(" words")[0] if blocks[0] else "-"
    print(f"{f[:-5]:16s} {p['total_cycles']:9d}  " + "  ".join(f"{p['phases'].get(ph, {}).get('cycles', 0):12d}" for ph in PH)
          + f"   {lw[0]:15d}  {sum(lw[1:]):18d}  {b0} / {', '.join(b) or '-'}")
sys.exit(1 if bad else 0)
