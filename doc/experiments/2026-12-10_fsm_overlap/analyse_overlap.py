# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""analyse_overlap.py <out.json> <layer>=<overlap.json> ...: summary of probe_overlap.py runs, one isolated layer each
(run_probe.py <tag> <checkpoint> <image> <layer>; doc/experiments/2026-12-10_fsm_overlap.md). From each run the first
layer (the probed one) is taken and labelled with <layer>.

  * per profiler phase, all layers together: cycles; busy cycles of every unit; co-busy cycles of every pair; cycles
    with 0, 1, 2, 3+ units busy; the overlap = (sum of the units' busy cycles) - (cycles with at least one unit busy),
    i.e. the busy cycles hidden behind another unit's (0 when the units take turns);
  * per layer: phase cycles, main-FSM state cycles, and for the compute passes (a pass = from one rising wght_buffer_en_r
    to the next): count, mean length, mean cycles of weight send, iact send, MAC, psum read, the share of the pass with
    a MAC, and how many MAC cycles fall into the weight / iact send;
  * main FSM: cycles per state per layer (for the FSM diagram); psum FSM: cycles per state per layer.
Prints a text report and writes the summary as JSON (with the cycle-by-cycle passes kept by the probe, for the Gantt
chart of the report)."""
import json
import os
import sys

FLAG_VI = {"dma_in": "DMA vào", "dma_out": "DMA ra", "convert": "bộ chuyển iact", "iact_send": "gửi iact → PE",
           "wght_send": "gửi weight → PE", "pe_load": "PE nạp", "pe_mac": "PE nhân (MAC)",
           "psum_read": "đọc psum từ PE", "quantize": "lượng tử", "iact_write": "ghi bộ đệm iact",
           "pool": "pooling"}
MAIN = {1: "GET_PARAMETERS", 2: "GET_ROUTER_CONFIG", 3: "GET_IACT", 4: "GET_WGHT", 5: "GET_BIAS", 6: "GET_QUANTIZE",
        7: "START_CONVERTER", 8: "CONVERT_IACT", 9: "WAIT_CYCLE", 10: "WAIT_FOR_RESULTS", 11: "RECEIVE_PSUMS_TO_IACT",
        12: "MAXPOOLING_READ", 13: "MAXPOOLING_SEND", 14: "MAXPOOLING_WAIT", 15: "GET_ACTIVATION", 0: "IDLE"}
PSUM = {0: "PSUM_IDLE", 1: "WAIT_TO_SEND_READY", 2: "CALCULATE_PSUM", 3: "PSUM_GET_RESULTS",
        4: "WAIT_FOR_SENDING_RESULTS", 5: "PSUM_SEND_RESULTS", 6: "SEND_PSUM_TO_IACT"}


def counters(masks, flags):
    """{phase: {cycles, busy, pairs, concurrency}} from the probe's "<phase>:<mask>" counts."""
    phases = {}
    for key, n in masks.items():
        phase, m = key.rsplit(":", 1)
        m = int(m)
        c = phases.setdefault(phase, {"cycles": 0, "busy": {f: 0 for f in flags}, "pairs": {}, "concurrency": {}})
        c["cycles"] += n
        busy = [f for i, f in enumerate(flags) if m >> i & 1]
        for f in busy:
            c["busy"][f] += n
        for i, a in enumerate(busy):
            for b in busy[i + 1:]:
                c["pairs"][a + "+" + b] = c["pairs"].get(a + "+" + b, 0) + n
        k = str(len(busy))
        c["concurrency"][k] = c["concurrency"].get(k, 0) + n
    return phases


def merge(into, c, flags):
    into["cycles"] += c["cycles"]
    for f in flags:
        into["busy"][f] += c["busy"].get(f, 0)
    for k, v in c["pairs"].items():
        into["pairs"][k] = into["pairs"].get(k, 0) + v
    for k, v in c["concurrency"].items():
        into["concurrency"][k] = into["concurrency"].get(k, 0) + v


def finish(c):
    c["any_busy"] = c["cycles"] - c["concurrency"].get("0", 0)
    c["overlap"] = sum(c["busy"].values()) - c["any_busy"]
    return c


def layer_summary(r, number):
    """The first layer of an isolated run r, labelled number."""
    flags = r["flags"]
    layer = r["layers"][0]
    end = r["layers"][1]["start_cycle"] if len(r["layers"]) > 1 else r["cycles"]
    phases = {k: finish(c) for k, c in counters(layer["masks"], flags).items()}
    main, psum = {}, {}
    states = r["states"] + [[r["cycles"], None, None]]
    for (c0, m, p), (c1, _, _) in zip(states, states[1:]):
        if c0 >= end:
            break
        c1 = min(c1, end)
        main[m] = main.get(m, 0) + (c1 - c0)
        if m in (10, 11):
            psum[p] = psum.get(p, 0) + (c1 - c0)
    info = {"layer": number, "cycles": sum(c["cycles"] for c in phases.values()), "phases": phases,
            "main_states": {MAIN.get(k, str(k)): v for k, v in sorted(main.items())},
            "psum_states": {PSUM.get(k, str(k)): v for k, v in sorted(psum.items())},
            "passes": len(layer["passes"]), "kept": layer["kept"]}
    passes = layer["passes"]
    if passes:
        n = len(passes)
        mean = {"cycles": sum(p["cycles"] for p in passes) / n}
        for f in ("wght_send", "iact_send", "pe_mac", "psum_read"):
            bit = 1 << flags.index(f)
            mean[f] = sum(v for p in passes for m, v in p["masks"].items() if int(m) & bit) / n
        info["pass_mean"] = mean
        c = phases.get("compute")
        if c:
            info["compute_mac_share"] = c["busy"]["pe_mac"] / c["cycles"]
            info["mac_during_wght_send"] = c["pairs"].get("wght_send+pe_mac", 0)
            info["mac_during_iact_send"] = c["pairs"].get("iact_send+pe_mac", 0)
            info["load_during_psum_read"] = c["pairs"].get("wght_send+psum_read", 0)
    return info


def summarise(runs):
    """runs: [(layer number, probe result)]."""
    flags = runs[0][1]["flags"]
    layers = [layer_summary(r, n) for n, r in runs]
    phases = {}
    for L in layers:
        for name, c in L["phases"].items():
            merge(phases.setdefault(name, {"cycles": 0, "busy": {f: 0 for f in flags}, "pairs": {}, "concurrency": {}}),
                  c, flags)
    phases = {k: finish(c) for k, c in phases.items()}
    return {"phases": phases, "layers": layers, "cycles": sum(L["cycles"] for L in layers), "flags": flags}


def report(s):
    flags = s["flags"]
    print(f"cycles {s['cycles']}")
    for name, c in sorted(s["phases"].items(), key=lambda kv: -kv[1]["cycles"]):
        busy = ", ".join(f"{FLAG_VI[f]} {100.0 * v / c['cycles']:.1f} %" for f, v in c["busy"].items() if v)
        print(f"\n{name}: {c['cycles']} cycles, any unit busy {c['any_busy']}, overlap {c['overlap']} "
              f"({100.0 * c['overlap'] / max(c['cycles'], 1):.1f} %)\n  busy: {busy}")
        pairs = sorted(c["pairs"].items(), key=lambda kv: -kv[1])
        if pairs:
            print("  together: " + ", ".join(f"{k} {v}" for k, v in pairs[:8]))
        print("  units busy at once: " + ", ".join(f"{k}: {v}" for k, v in sorted(c["concurrency"].items())))
    print("\nlayer  cycles  passes  pass  wght  iact  mac  psum_read  MAC share  MAC during wght/iact send")
    for L in s["layers"]:
        if L["passes"]:
            m = L["pass_mean"]
            print(f"{L['layer']:5d} {L['cycles']:7d} {L['passes']:7d} {m['cycles']:5.0f} {m['wght_send']:5.0f} "
                  f"{m['iact_send']:5.0f} {m['pe_mac']:4.0f} {m['psum_read']:9.0f} "
                  f"{100 * L.get('compute_mac_share', 0):9.1f} % {L.get('mac_during_wght_send', 0)} / "
                  f"{L.get('mac_during_iact_send', 0)}")
        else:
            print(f"{L['layer']:5d} {L['cycles']:7d}       0")


def main():
    out = sys.argv[1]
    runs = []
    for arg in sys.argv[2:]:
        number, path = arg.split("=", 1)
        runs.append((int(number), json.load(open(path))))
    s = summarise(runs)
    report(s)
    with open(out, "w") as f:
        json.dump(s, f)


if __name__ == "__main__":
    main()
