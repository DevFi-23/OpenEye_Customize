# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""N:M0 P1.6 (plan doc/experiments/2026-12-17_nm0_proposal/plan.md): the measured cycles of option C against the
estimate of the proposal (report doc/reports/2026-12-17_DeXuat_NM0, section 7.2).

Inputs: the RTL profiles of P1.5 (p15_rtl/<name>_<on|off>_<image>.json, Verilator, image 0, mode (1,1)) and, when
present, the busy-flag probe of one isolated layer L3 (p16_probe/<name>_<on|off>.json, p16_probe.sh, the probe of
doc/experiments/2026-12-10_fsm_overlap; a pass = from one rising wght_buffer_en_r to the next).

Tables:
  A  whole network, image 0: total and phases for base, nm50_ft, nm25_sr, flag off and on;
  B  option C on the same model (flag off - flag on), per phase: the main number of P1.6;
  C  against the estimate: 931,228 -> ~639,430 (50 %) / ~538,655 (25 %), made on the base run before act_round
     (floor rounding, 931,228); the base run of today is 934,170, so the estimate is also given scaled to it;
     and the reduction against base split into the weight zeros (flag off, already today) and option C (the flag);
  D  per conv layer: compute and load_wght cycles, flag off and on, for nm50_ft and nm25_sr;
  E  one pass of L3: profile (compute cycles / 512 passes) and probe (per pass: length, weight send, iact send, MAC,
     psum read, weight send under iact send) against the pass model of the estimate: pass = max(weight send, iact send)
     + MAC + 19, weight send = 96 d + 2, MAC = 88 d, iact send = 72 (d = weight density): dense 205; flag off 161 (50 %)
     / 139 (25 %), the MAC already shrinks with the zero weights; flag on 135 / 113. The probe's last pass runs on to the
     end of the layer (writeback, ~4,300 cycles), so its mean over all 512 passes (the definition of the 205 measured on
     2026-12-10, which the model is built on) is ~8 cycles above the real pass; "pass" below is the mean over the first
     511, "all 512" the old definition.
From the repository root: python3 doc/experiments/2026-12-21_nm0_p1/p16_compare.py [--json FILE]"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
RTL = os.path.join(HERE, "p15_rtl")
PROBE = os.path.join(HERE, "p16_probe")
PHASES = ["load_wght", "compute", "convert_iact", "writeback", "pooling"]
RUNS = [("base", "off"), ("base", "on"), ("nm50_ft", "off"), ("nm50_ft", "on"), ("nm25_sr", "off"), ("nm25_sr", "on")]
ESTIMATE_BASE = 931228
ESTIMATE = {"nm50_ft": 639430, "nm25_sr": 538655}
DENSITY = {"base": 1.0, "nm50_ft": 0.5, "nm25_sr": 0.25}
L3_PASSES = 512                                       # doc/experiments/2026-12-10_fsm_overlap.md, section 3


def load(name, flag, image=0):
    with open(os.path.join(RTL, f"{name}_{flag}_{image}.json")) as f:
        return json.load(f)


def phases(p):
    out = {ph: p["phases"].get(ph, {}).get("cycles", 0) for ph in PHASES}
    out["other"] = p["total_cycles"] - sum(out.values())
    out["total"] = p["total_cycles"]
    return out


def pct(new, old):
    return 100.0 * (new - old) / old if old else 0.0


def model_pass(d, flag):
    wght = 96 * d + 2 if flag == "on" or d == 1.0 else 98          # flag off: the dense block, 98 cycles
    return max(wght, 72) + 88 * d + 19, wght, 88 * d


def main():
    result = {}
    cols = PHASES + ["other", "total"]
    print("A. Whole network, image 0, mode (1,1) (p15_rtl, Verilator)\n")
    print(f"{'run':14s}" + "".join(f"{c:>13s}" for c in cols))
    table = {}
    for name, flag in RUNS:
        t = table[(name, flag)] = phases(load(name, flag))
        print(f"{name + ' ' + flag:14s}" + "".join(f"{t[c]:13,d}" for c in cols))
    result["A"] = {f"{n}_{f}": v for (n, f), v in table.items()}

    print("\nB. Option C on the same model: flag on - flag off (cycles, % of flag off)\n")
    print(f"{'model':14s}" + "".join(f"{c:>20s}" for c in cols))
    result["B"] = {}
    for name in ("base", "nm50_ft", "nm25_sr"):
        off, on = table[(name, "off")], table[(name, "on")]
        result["B"][name] = {c: on[c] - off[c] for c in cols}
        print(f"{name:14s}" + "".join(f"{on[c] - off[c]:>11,d} ({pct(on[c], off[c]):+5.1f} %)" for c in cols))

    print("\nC. Against the estimate (total cycles, image 0)\n")
    base = table[("base", "off")]["total"]
    result["C"] = {}
    for name in ("nm50_ft", "nm25_sr"):
        est, est_scaled = ESTIMATE[name], ESTIMATE[name] * base / ESTIMATE_BASE
        off, on = table[(name, "off")]["total"], table[(name, "on")]["total"]
        r = result["C"][name] = {"estimate": est, "estimate_base": ESTIMATE_BASE, "estimate_scaled": round(est_scaled),
                                 "measured_on": on, "measured_off": off, "base": base,
                                 "estimate_change": pct(est, ESTIMATE_BASE), "measured_change": pct(on, base),
                                 "measured_vs_estimate_scaled": pct(on, est_scaled),
                                 "zero_weights": off - base, "option_c": on - off}
        print(f"{name}: estimate {ESTIMATE_BASE:,d} -> {est:,d} ({r['estimate_change']:+.1f} %); scaled to today's base "
              f"{base:,d}: {round(est_scaled):,d}; measured {on:,d} ({r['measured_change']:+.1f} % vs base), "
              f"{r['measured_vs_estimate_scaled']:+.1f} % vs the scaled estimate")
        print(f"   of the {base - on:,d} cycles saved against base: weight zeros (flag off, today) {base - off:,d} "
              f"({100 * (base - off) / (base - on):.0f} %), option C (the flag) {off - on:,d} "
              f"({100 * (off - on) / (base - on):.0f} %)")

    print("\nD. Per conv layer: compute / load_wght cycles, flag off -> on\n")
    result["D"] = {}
    for name in ("nm50_ft", "nm25_sr"):
        off, on = load(name, "off"), load(name, "on")
        print(f"{name}:")
        print(f"  {'layer':>5s} {'compute off':>12s} {'on':>9s} {'change':>9s}   {'load_wght off':>13s} {'on':>8s} {'change':>9s}")
        rows = []
        for a, b in zip(off["layers"], on["layers"]):
            if a["info"]["name"] != "Convolution2D":
                continue
            ca, cb = a["phases"]["compute"]["cycles"], b["phases"]["compute"]["cycles"]
            wa, wb = a["phases"]["load_wght"]["cycles"], b["phases"]["load_wght"]["cycles"]
            rows.append({"layer": a["index"], "compute_off": ca, "compute_on": cb, "load_wght_off": wa, "load_wght_on": wb})
            print(f"  {a['index']:5d} {ca:12,d} {cb:9,d} {pct(cb, ca):+8.1f} %   {wa:13,d} {wb:8,d} {pct(wb, wa):+8.1f} %")
        result["D"][name] = rows

    print("\nE. One pass of L3 (layer 3: conv 32 -> 64 channels, 16 x 16, 512 passes; probe means over passes 1-511)\n")
    print(f"{'run':14s} {'profile':>8s} {'pass':>6s} {'all 512':>8s} {'wght send':>10s} {'iact send':>10s} {'MAC':>6s} "
          f"{'psum read':>10s} {'wght|iact':>10s} {'MAC share':>10s}   model: pass (wght send, MAC)")
    result["E"] = {}
    for name, flag in RUNS:
        if (name, flag) == ("base", "on"):
            continue
        prof = load(name, flag)
        l3 = next(l for l in prof["layers"] if l["index"] == 3)
        per_pass = l3["phases"]["compute"]["cycles"] / L3_PASSES
        row = {"profile_per_pass": per_pass}
        path = os.path.join(PROBE, f"{name}_{flag}.json")
        probe = "     -" + " " * 72
        if os.path.exists(path):
            with open(path) as f:
                r = json.load(f)
            flags, layer = r["flags"], r["layers"][0]
            passes = layer["passes"]
            bits = {f: 1 << flags.index(f) for f in flags}

            def busy(p, *names):
                return sum(v for m, v in p["masks"].items() if all(int(m) & bits[n] for n in names))
            head = passes[:-1]
            n = len(head)
            mean = {k: sum(busy(p, *k.split("|")) for p in head) / n
                    for k in ("wght_send", "iact_send", "pe_mac", "psum_read", "wght_send|iact_send")}
            compute = [0, 0]                                   # MAC cycles, all cycles of the compute phase
            for key, v in layer["masks"].items():              # "<phase>:<mask>"
                phase, m = key.rsplit(":", 1)
                if phase == "compute":
                    compute[1] += v
                    compute[0] += v if int(m) & bits["pe_mac"] else 0
            row.update(probe_passes=len(passes), pass_cycles=sum(p["cycles"] for p in head) / n,
                       pass_cycles_all=sum(p["cycles"] for p in passes) / len(passes), **mean)
            if compute[1]:
                row["compute_mac_share"] = compute[0] / compute[1]
            share = f"{100 * row['compute_mac_share']:8.1f} %" if "compute_mac_share" in row else " " * 10
            probe = (f"{row['pass_cycles']:6.1f} {row['pass_cycles_all']:8.1f} {mean['wght_send']:10.1f} "
                     f"{mean['iact_send']:10.1f} {mean['pe_mac']:6.1f} {mean['psum_read']:10.1f} "
                     f"{mean['wght_send|iact_send']:10.1f} {share}")
        mp, mw, mm = model_pass(DENSITY[name], flag)
        row.update(model_pass=mp, model_wght_send=mw, model_mac=mm)
        result["E"][f"{name}_{flag}"] = row
        print(f"{name + ' ' + flag:14s} {per_pass:8.1f} {probe}   {mp:.0f} ({mw:.0f}, {mm:.0f})")

    out = sys.argv[sys.argv.index("--json") + 1] if "--json" in sys.argv else os.path.join(HERE, "p16_compare.json")
    with open(out, "w") as f:
        json.dump(result, f, indent=1)


if __name__ == "__main__":
    main()
