# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Cycle model of the P2 options (doc/experiments/2026-12-23_p2_design.md): replays the measured passes of every layer
(run_passes.sh, passes/<net>_L<layer>.json) under the start rules of each option. What a pass does is taken as measured
(length of the MAC, of the weight send, of the iact send, of the read-out); only the moment it may start changes.
All times are cycles at OpenEye_FPGA; c = start pulse of a pass.

Start rule today:   c[k+1] = max(weight send end, iact send end, psum_transmitted) + START (checked against the measured c)
Options (cumulative switches):
  iact2   two iact banks in the PE: the iact send of pass k+1 starts IACT_TRIG after c[k] (today: after the MAC of k)
  early   the next pass may start once every PE has finished its read-out (pe_send falls), not once the last psum is
          back in the psum buffer (psum_transmitted), 25 cycles later
  wght2   two weight banks: the weight send of pass k+1 starts with its iact send
  free    the iact (and weight) send of pass k+1 starts as soon as the send of pass k is over and the bank of pass k-1
          is free (end of its MAC), not at c[k]
  psum2   two psum banks: the next pass may start 2 cycles after the MAC; the read-out of k-1 must be over
  half    the iact send takes half the cycles (plan P4, not part of P2: shows what the floor costs)
The Dense layer (16) keeps today's path in every option (design section 4.6).
Usage: python p2_model.py [--json out.json]"""
import json
import os
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
P1 = os.path.join(HERE, "..", "2026-12-21_nm0_p1")
P15 = os.path.join(P1, "p15_rtl")
PSUM_PERIOD = 53    # the psum FSM's own loop: 1 WAIT + 18 CALCULATE_PSUM + 33 PSUM_GET_RESULTS + 1 (measured, 16 psums)
NETS = {"nm50_ft": "nm50_ft_on_0.json", "nm25_sr": "nm25_sr_on_0.json"}
LAYERS = [0, 1, 3, 4, 6, 7, 8, 10, 11, 12, 13, 14, 15, 16]
IACT_TRIG = 8       # c[k] -> first iact word of pass k+1 (2 to see the start at OpenEye_FPGA, 1 pulse, 4 encoder, 1 spare)
PA2 = ("iact2", "early", "wght2")
OPTIONS = [("today", ()), ("A=PA1", ("iact2",)), ("A+E", ("iact2", "early")), ("A+B", ("iact2", "wght2")),
           ("A+B+E=PA2", PA2), ("PA2+F=PA3", PA2 + ("free",)), ("PA3+psum2", ("iact2", "wght2", "psum2", "free")),
           ("PA2+P4", PA2 + ("half",)), ("PA3+P4", PA2 + ("free", "half"))]
DENSE = (16,)


def passes(path):
    """Measured passes: per pass the offsets from its start pulse c."""
    d = json.load(open(path))
    e = d["edges"]
    rise = {k: v[::2] for k, v in e.items()}
    fall = {k: v[1::2] for k, v in e.items()}
    c = rise["compute"]
    out = []
    for i, t in enumerate(c):
        nxt = c[i + 1] if i + 1 < len(c) else 10 ** 9

        def first(lst, lo=t):
            return next((x for x in lst if lo < x), None)
        p = {"c": t, "mac_end": None}
        macs = [x for x in fall["pe_mac"] if t < x <= nxt]
        p["mac"] = sum(b - a for a, b in zip([x for x in rise["pe_mac"] if t < x <= nxt], macs))
        p["mac_end"] = (macs[-1] if macs else t + 6) - t
        p["send_end"] = (first(fall["pe_send"]) or t) - t
        p["tx"] = (first([x for x in rise["psum_tx"]], t + 3) or t) - t
        p["psum_out"] = (first(fall["psum_out"]) or t) - t
        out.append(p)
    # sends: the i-th iact / weight burst belongs to pass i (one burst per pass, checked)
    info = {"iact_bursts": len(rise["iact_en"]), "wght_bursts": len(rise["wght_en"]), "passes": len(c),
            "max_empty": max([n for _, n in d["empty"]] + [0])}
    for i, p in enumerate(out):
        for name in ("iact_en", "wght_en"):
            if len(rise[name]) == len(c):
                p[name] = (rise[name][i], fall[name][i])
    return out, info


def passes_p16(path):
    """The passes of L3 of the 2026-12-22 probe (p16_probe, first / last busy cycle per pass) in the same form; used for
    base, which run_passes.sh does not run. The last pass is left out (it runs to the end of the write-back there)."""
    out = []
    for p in json.load(open(path))["layers"][0]["passes"][:-1]:
        f, la = p["first"], p["last"]
        c = p["start"] + f["pe_mac"] - 6
        end = p["start"] + la["pe_mac"] + 1 - c
        out.append({"c": c, "mac": end - 6, "mac_end": end, "send_end": end + 28, "tx": end + 53,
                    "iact_en": (p["start"] + f["iact_send"], p["start"] + la["iact_send"] + 1),
                    "wght_en": (p["start"] + 2, p["start"] + la["wght_send"] + 1)})
    return out


def replay(ps, opt):
    """Start pulses of every pass under the option's rules (the first pass as measured)."""
    n = len(ps)
    c = [ps[0]["c"]]
    i_end, w_end = ps[0]["iact_en"][1], ps[0]["wght_en"][1]
    limits = {}
    tx_before = None
    for k in range(n - 1):
        p, q = ps[k], ps[k + 1]
        I = q["iact_en"][1] - q["iact_en"][0]
        I = (I + 1) // 2 if "half" in opt else I
        W = q["wght_en"][1] - q["wght_en"][0]
        # today's start of the sends, relative to c[k] (after the MAC of k)
        i_today = q["iact_en"][0] - p["c"]
        w_today = q["wght_en"][0] - p["c"]
        # the read-out of k waits until the psum FSM has finished k-1 (never the case today)
        late = max(0, tx_before + PSUM_PERIOD - (c[k] + p["tx"])) if opt and tx_before is not None else 0
        tx_before = c[k] + p["tx"] + late
        free = c[k - 1] + ps[k - 1]["mac_end"] + 4 if k else 0      # the bank of pass k-1 is free
        start_i = c[k] + (IACT_TRIG if "iact2" in opt else i_today)
        start_w = c[k] + (IACT_TRIG if "wght2" in opt else w_today)
        if "free" in opt:
            start_i = max(i_end + 5, free)
            if "wght2" in opt:
                start_w = max(w_end + 5, free)
        i_end, w_end = start_i + I, start_w + W
        r = {"iact": i_end + 3, "wght": w_end + 3}
        if "psum2" in opt:
            r["mac"] = c[k] + p["mac_end"] + 2
            if k:
                r["psum"] = c[k - 1] + ps[k - 1]["tx"] + 3
        elif "early" in opt:
            r["psum"] = c[k] + p["send_end"] + late + 1
        else:
            r["psum"] = c[k] + p["tx"] + late + 3
        lim = max(r, key=r.get)
        limits[lim] = limits.get(lim, 0) + 1
        c.append(r[lim])
    return c, limits


def main():
    res = {}
    for net, prof in NETS.items():
        whole = json.load(open(os.path.join(P15, prof)))
        total = whole["total_cycles"]
        saved = {o: 0 for o, _ in OPTIONS}
        print(f"== {net}: whole network today {total:,}")
        print(f"{'layer':>5} {'passes':>6} {'MAC':>6} {'W':>4} {'I':>4} {'today':>7} {'err':>5} " +
              " ".join(f"{o:>10}" for o, _ in OPTIONS[1:]) + "   limits (PA1 | A+E | PA2)")
        for layer in LAYERS:
            path = os.path.join(HERE, "passes", f"{net}_L{layer}.json")
            if not os.path.exists(path):
                print(f"{layer:5d}  no data")
                continue
            ps, info = passes(path)
            if "iact_en" not in ps[0] or "wght_en" not in ps[0]:
                print(f"{layer:5d} {len(ps):6d}  bursts != passes: {info}")
                continue
            m = [b["c"] - a["c"] for a, b in zip(ps, ps[1:])]
            row = {}
            lims = {}
            for o, sw in OPTIONS:
                c, lim = replay(ps, () if layer in DENSE else sw)
                row[o] = (c[-1] - c[0]) / (len(ps) - 1)
                lims[o] = lim
                saved[o] += (ps[-1]["c"] - ps[0]["c"]) - (c[-1] - c[0])
            err = max(abs(a - b["c"]) for a, b in zip(replay(ps, ())[0], ps))
            W = st.mean(p["wght_en"][1] - p["wght_en"][0] for p in ps)
            I = st.mean(p["iact_en"][1] - p["iact_en"][0] for p in ps)
            mac = st.mean(p["mac"] for p in ps)
            res[f"{net}_L{layer}"] = {"passes": len(ps), "measured": st.mean(m), "mac": mac, "W": W, "I": I, **row}
            print(f"{layer:5d} {len(ps):6d} {mac:6.1f} {W:4.0f} {I:4.0f} {st.mean(m):7.1f} {err:5d} " +
                  " ".join(f"{row[o]:10.1f}" for o, _ in OPTIONS[1:]) + "   " +
                  " | ".join(str(lims[o]) for o in ("A=PA1", "A+E", "A+B+E=PA2")) +
                  (f"  empty PEs {info['max_empty']}" if info["max_empty"] else ""))
        print("whole network (compute saved, other phases as measured):")
        for o, _ in OPTIONS:
            t = total - saved[o]
            res[f"{net}_{o}"] = t
            print(f"  {o:12s} {t:9,.0f}  {100 * (t - total) / total:+6.1f} %")
        print()
    ps = passes_p16(os.path.join(P1, "p16_probe", "base_off.json"))
    print("== base, one pass of L3 only (2026-12-22 probe)")
    for o, sw in OPTIONS:
        c, lim = replay(ps, sw)
        res[f"base_L3_{o}"] = (c[-1] - c[0]) / (len(ps) - 1)
        print(f"  {o:12s} {res[f'base_L3_{o}']:7.1f}   {lim}")
    if "--json" in sys.argv:
        json.dump(res, open(sys.argv[sys.argv.index("--json") + 1], "w"), indent=1)


main()
