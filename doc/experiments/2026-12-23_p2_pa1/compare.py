# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""N:M0 P2 stage 1 (PA1): the measured cycles against today's hardware and against the model of the design
(doc/experiments/2026-12-23_p2_design/p2_model.py), for both levels of weight zeros and base.

Inputs: rtl/<model>_po<0|1>_<image>_verilator.json (run_vgg.sh, whole network), passes/<model>_L<layer>.json
(run_passes.sh, Icarus, PASS_OVERLAP = 1) and the same layers with 0 from ../2026-12-23_p2_design/passes.
Tables: A whole network and phases; B PASS_OVERLAP = 0 against the runs saved before P2 (every phase of every layer must
be equal); C per layer the mean distance of two starts: today, model of PA1, measured, and what the last condition of the
starts was; D the design's fixed distances measured again.
From the repository root: python3 doc/experiments/2026-12-23_p2_pa1/compare.py"""
import contextlib
import io
import json
import os
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DESIGN = os.path.join(HERE, os.pardir, "2026-12-23_p2_design")
P15 = os.path.join(HERE, os.pardir, "2026-12-21_nm0_p1", "p15_rtl")
sys.path.insert(0, DESIGN)
with contextlib.redirect_stdout(io.StringIO()):      # the module prints its own tables
    import p2_model as model

NAMES = {"nm50_ft": "50 %", "nm25_sr": "25 %", "base": "base"}
OLD = {"nm50_ft": "nm50_ft_on", "nm25_sr": "nm25_sr_on", "base": "base_on"}
LIMIT = {"nm50_ft": 572000, "nm25_sr": 482500}


def load(path):
    return json.load(open(path)) if os.path.exists(path) else None


def rtl(name, po, image):
    return load(os.path.join(HERE, "rtl", f"{name}_po{po}_{image}_verilator.json"))


def flat(p):
    out = {("total",): p["total_cycles"]}
    for layer in p["layers"]:
        for ph, v in layer["phases"].items():
            out[(layer["index"], ph)] = v["cycles"]
    return out


def main():
    print("A. whole network, cycles (Verilator)")
    print(f"{'model':8s} {'image':>5s} {'today':>9s} {'PA1':>9s} {'change':>8s}   {'compute today':>13s} {'PA1':>9s} {'change':>8s}"
          f"   other phases   gate")
    for name in NAMES:
        for image in (0, 1):
            a, b = rtl(name, 0, image), rtl(name, 1, image)
            if not a or not b:
                print(f"{name:8s} {image:5d}  missing: {'PASS_OVERLAP 0 ' if not a else ''}{'PASS_OVERLAP 1' if not b else ''}")
                continue
            ta, tb = a["total_cycles"], b["total_cycles"]
            ca, cb = (p["phases"]["compute"]["cycles"] for p in (a, b))
            gate = "" if name not in LIMIT else f"<= {LIMIT[name]:,}: {'met' if tb <= LIMIT[name] else 'NOT met'}"
            print(f"{name:8s} {image:5d} {ta:9,d} {tb:9,d} {100 * (tb - ta) / ta:+7.1f} %   {ca:13,d} {cb:9,d} "
                  f"{100 * (cb - ca) / ca:+7.1f} %   {(tb - cb) - (ta - ca):+12,d}   {gate}")
    print("\nB. PASS_OVERLAP = 0 against the runs saved before P2 (2026-12-21, same streams)")
    for name in NAMES:
        for image in (0, 1):
            a, old = rtl(name, 0, image), load(os.path.join(P15, f"{OLD[name]}_{image}.json"))
            if a and old:
                fa, fo = flat(a), flat(old)
                d = [k for k in sorted(set(fa) | set(fo), key=str) if fa.get(k) != fo.get(k)]
                print(f"{name:8s} image {image}: {len(fa)} values, {len(d)} differ {d[:4] if d else ''}")
    print("\nC. per layer, mean cycles from one pass start to the next (Icarus, image 0)")
    print(f"{'':8s} {'layer':>5s} {'passes':>6s} {'today':>7s} {'model':>7s} {'PA1':>7s} {'diff':>6s}   last condition of the starts")
    offsets, sums = [], {}
    for name in NAMES:
        for layer in model.LAYERS:
            new = os.path.join(HERE, "passes", f"{name}_L{layer}.json")
            if not os.path.exists(new):
                continue
            ps, info = model.passes(new)
            step = [b["c"] - a["c"] for a, b in zip(ps, ps[1:])]
            old = os.path.join(DESIGN, "passes", f"{name}_L{layer}.json")
            today = expect = None
            if os.path.exists(old):
                qs, _ = model.passes(old)
                today = (qs[-1]["c"] - qs[0]["c"]) / (len(qs) - 1)
                c, _ = model.replay(qs, () if layer in model.DENSE else ("iact2",))
                expect = (c[-1] - c[0]) / (len(c) - 1)
                assert len(qs) == len(ps), (name, layer, len(qs), len(ps))
                s = sums.setdefault(name, [0, 0, 0])
                for i, v in enumerate((today, expect, st.mean(step))):
                    s[i] += v * (len(ps) - 1)
            last = {}
            for p, q in zip(ps, ps[1:]):
                ends = {"psum": p["c"] + p["tx"] + 2}
                for key, label in (("iact_en", "iact"), ("wght_en", "wght")):
                    if key in q:
                        ends[label] = q[key][1] + 3
                if layer in model.DENSE:
                    continue
                late = max(ends, key=ends.get)
                last[late] = last.get(late, 0) + 1
                offsets.append((q["c"] - max(ends.values()), q["iact_en"][0] - p["c"] if "iact_en" in q else None,
                                q["wght_en"][0] - p["c"] - p["mac_end"] if "wght_en" in q else None))
            fmt = lambda v: f"{v:7.1f}" if v is not None else f"{'-':>7s}"   # noqa: E731
            diff = f"{st.mean(step) - expect:+6.1f}" if expect is not None else f"{'-':>6s}"
            print(f"{NAMES[name]:8s} {layer:5d} {len(ps):6d} {fmt(today)} {fmt(expect)} {fmt(st.mean(step))} {diff}   "
                  f"{last if last else '(original flow)'}" + (f"  empty PEs up to {info['max_empty']}" if info["max_empty"] else ""))
    for name, s in sums.items():
        print(f"{NAMES[name]:8s} compute passes of all layers: today {s[0]:,.0f}, model {s[1]:,.0f}, measured {s[2]:,.0f}")
    if offsets:
        print("\nD. fixed distances over all passes of the overlapped layers (min / max)")
        for i, text in enumerate(("start - last condition (iact / weight end + 3, psum_transmitted + 2)",
                                  "start of pass k -> first activation word of pass k+1", "MAC end of pass k -> first weight word of pass k+1")):
            v = [o[i] for o in offsets if o[i] is not None]
            if v:
                print(f"  {text}: {min(v)} / {max(v)}  ({len(v)} passes)")


if __name__ == "__main__":
    main()
