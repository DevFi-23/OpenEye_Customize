# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""N:M0 P2 stage 2 (PA2): the measured cycles against today's hardware (PASS_OVERLAP = 0), stage 1 (1) and the model of
the design (doc/experiments/2026-12-23_p2_design/p2_model.py), for both levels of weight zeros and base.

Inputs: rtl/<model>_po<0|1|2>_<image>_verilator.json (run_vgg.sh, whole network), the same of stage 1 in
../2026-12-23_p2_pa1/rtl, passes/<model>_L<layer>.json (run_passes.sh, Icarus, PASS_OVERLAP = 2) and the same layers with
0 and 1 from ../2026-12-23_p2_design/passes and ../2026-12-23_p2_pa1/passes.
Tables: A whole network; B the builds with 0 and 1 against the runs saved in stage 1 (every phase of every layer must be
equal); C per layer the mean distance of two starts and what the last condition of the starts was; D the fixed distances
of the design measured on every pass.
From the repository root: python3 doc/experiments/2026-12-24_p2_pa2/compare.py"""
import contextlib
import io
import json
import os
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DESIGN = os.path.join(HERE, os.pardir, "2026-12-23_p2_design")
STAGE1 = os.path.join(HERE, os.pardir, "2026-12-23_p2_pa1")
sys.path.insert(0, DESIGN)
with contextlib.redirect_stdout(io.StringIO()):      # the module prints its own tables
    import p2_model as model

NAMES = {"nm50_ft": "50 %", "nm25_sr": "25 %", "base": "base"}
LIMIT = {"nm50_ft": 508000, "nm25_sr": 470500}


def load(path):
    return json.load(open(path)) if os.path.exists(path) else None


def rtl(where, name, po, image):
    return load(os.path.join(where, "rtl", f"{name}_po{po}_{image}_verilator.json"))


def flat(p):
    out = {("total",): p["total_cycles"]}
    for layer in p["layers"]:
        for ph, v in layer["phases"].items():
            out[(layer["index"], ph)] = v["cycles"]
    return out


def main():
    print("A. whole network, cycles (Verilator); phases other than compute must not change")
    print(f"{'model':8s} {'image':>5s} {'today':>9s} {'PA1':>9s} {'PA2':>9s} {'to today':>9s} {'to PA1':>8s}   "
          f"{'compute today':>13s} {'PA1':>9s} {'PA2':>9s} {'to today':>9s}   other phases   gate")
    for name in NAMES:
        for image in (0, 1):
            runs = [rtl(STAGE1, name, 0, image), rtl(STAGE1, name, 1, image), rtl(HERE, name, 2, image)]
            if None in runs:
                print(f"{name:8s} {image:5d}  missing: {[i for i, r in enumerate(runs) if r is None]}")
                continue
            t = [r["total_cycles"] for r in runs]
            c = [r["phases"]["compute"]["cycles"] for r in runs]
            gate = "" if name not in LIMIT else f"<= {LIMIT[name]:,}: {'met' if t[2] <= LIMIT[name] else 'NOT met'}"
            print(f"{name:8s} {image:5d} {t[0]:9,d} {t[1]:9,d} {t[2]:9,d} {100 * (t[2] - t[0]) / t[0]:+7.1f} % "
                  f"{100 * (t[2] - t[1]) / t[1]:+6.1f} %   {c[0]:13,d} {c[1]:9,d} {c[2]:9,d} "
                  f"{100 * (c[2] - c[0]) / c[0]:+7.1f} %   {(t[2] - c[2]) - (t[0] - c[0]):+12,d}   {gate}")
    print("\nB. the builds with PASS_OVERLAP = 0 and 1 against the runs saved in stage 1")
    for po in (0, 1):
        for name in NAMES:
            for image in (0, 1):
                a, old = rtl(HERE, name, po, image), rtl(STAGE1, name, po, image)
                if a and old:
                    fa, fo = flat(a), flat(old)
                    d = [k for k in sorted(set(fa) | set(fo), key=str) if fa.get(k) != fo.get(k)]
                    print(f"PASS_OVERLAP {po} {name:8s} image {image}: {len(fa)} values, {len(d)} differ {d[:4] if d else ''}")
    print("\nC. per layer, mean cycles from one pass start to the next (Icarus, image 0)")
    print(f"{'':8s} {'layer':>5s} {'passes':>6s} {'today':>7s} {'PA1':>7s} {'model':>7s} {'PA2':>7s} {'diff':>6s}   "
          f"last condition of the starts")
    offsets, sums = [], {}

    def mean_step(ps):
        return (ps[-1]["c"] - ps[0]["c"]) / (len(ps) - 1)
    for name in NAMES:
        for layer in model.LAYERS:
            new = os.path.join(HERE, "passes", f"{name}_L{layer}.json")
            if not os.path.exists(new):
                continue
            ps, info = model.passes(new)
            pa1 = os.path.join(STAGE1, "passes", f"{name}_L{layer}.json")
            before = mean_step(model.passes(pa1)[0]) if os.path.exists(pa1) else None
            old = os.path.join(DESIGN, "passes", f"{name}_L{layer}.json")
            today = expect = None
            if os.path.exists(old):
                qs, _ = model.passes(old)
                assert len(qs) == len(ps), (name, layer, len(qs), len(ps))
                today = mean_step(qs)
                c, _ = model.replay(qs, () if layer in model.DENSE else model.PA2)
                expect = (c[-1] - c[0]) / (len(c) - 1)
                s = sums.setdefault(name, [0, 0, 0, 0])
                for i, v in enumerate((today, before, expect, mean_step(ps))):
                    s[i] += v * (len(ps) - 1)
            last = {}
            for p, q in zip(ps, ps[1:]):
                if layer in model.DENSE:
                    continue
                ends = {"PEs idle": p["c"] + p["send_end"] + 1}
                for key, label in (("iact_en", "iact"), ("wght_en", "wght")):
                    if key in q:
                        ends[label] = q[key][1] + 3
                late = max(ends, key=ends.get)
                last[late] = last.get(late, 0) + 1
                offsets.append((q["c"] - max(ends.values()), q["iact_en"][0] - p["c"] if "iact_en" in q else None,
                                q["wght_en"][0] - p["c"] if "wght_en" in q else None, q["c"] - p["c"] - p["tx"]))
            fmt = lambda v: f"{v:7.1f}" if v is not None else f"{'-':>7s}"   # noqa: E731
            diff = f"{mean_step(ps) - expect:+6.1f}" if expect is not None else f"{'-':>6s}"
            print(f"{NAMES[name]:8s} {layer:5d} {len(ps):6d} {fmt(today)} {fmt(before)} {fmt(expect)} {fmt(mean_step(ps))} "
                  f"{diff}   {last if last else '(original flow)'}" +
                  (f"  empty PEs up to {info['max_empty']}" if info["max_empty"] else ""))
    for name, s in sums.items():
        print(f"{NAMES[name]:8s} compute passes of all layers: today {s[0]:,.0f}, PA1 {s[1]:,.0f}, model {s[2]:,.0f}, "
              f"measured {s[3]:,.0f}")
    if offsets:
        print("\nD. fixed distances over all passes of the overlapped layers (min / max)")
        for i, text in enumerate(("start - last condition (iact / weight end + 3, first cycle with all PEs idle + 1)",
                                  "start of pass k -> first activation word of pass k+1",
                                  "start of pass k -> first weight word of pass k+1",
                                  "start of pass k+1 - results of pass k back in the psum buffer (negative: early)")):
            v = [o[i] for o in offsets if o[i] is not None]
            if v:
                print(f"  {text}: {min(v)} / {max(v)}, mean {st.mean(v):.1f}  ({len(v)} passes)")


if __name__ == "__main__":
    main()
