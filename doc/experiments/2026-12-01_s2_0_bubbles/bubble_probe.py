"""Step S2.0 (doc/experiments/2026-12-01_s2_0_bubbles.md): idle cycles inside the passes of the current PE.v. Cocotb module,
run through run_bubbles.py: the unmodified OpenEye_FPGA_tb plus a monitor. Observation only, no RTL or testbench logic
changed.

For every PE of every cluster two coroutines wait for value changes (not for every clock edge, so the large Table 3
configurations stay affordable) of
  * current_state_computing (0 IDLE, 1-5 LOADING_1-5, 6 CALCULATING, 7 WAIT_TO_SEND_PSUM, 8 SEND_PSUM, 9 EMPTY_PASS),
  * values_valid (the multiplier enable: one MAC beat of PARALLEL_MACS weights in every cycle it is 1).
A pass runs from IDLE -> LOADING_1 (or -> EMPTY_PASS) to the entry into SEND_PSUM. Per pass:
  beats    = cycles with values_valid = 1,
  span     = last beat - first beat + 1,
  bubbles  = span - beats (cycles without a beat between the first and the last beat of the pass),
  startup  = first beat - pass start (LOADING_1 entry),
  tail     = entry into WAIT_TO_SEND_PSUM - (last beat + 1) (negative when beats continue in WAIT_TO_SEND_PSUM),
  gaps     = lengths of the runs of values_valid = 0 between two beats.
A per-PE block that would issue one beat per cycle (step S2, pe_b) would save `bubbles` cycles in that pass.
The main FSM (fsm_current_state) is watched too: its entries into GET_PARAMETERS (1) mark the layer starts, as in the
profiler, so that the passes can be split per layer.
Output bubbles.json in the simulation directory: totals and histograms per PE, the layer starts, and per pass
[start, WAIT entry, bubbles, beats, empty], so that the saving of a cluster (all its PEs must reach WAIT_TO_SEND_PSUM)
can be estimated offline."""
import json
import os
from collections import Counter

import cocotb
from cocotb.utils import get_sim_steps, get_sim_time

import OpenEye_FPGA_tb as tb


def _int(sig):
    try:
        return int(sig.value)
    except (ValueError, AttributeError):
        return None


def _pes(dut):
    """All PEs: (cluster x, cluster y, PE column, PE row) -> handle. Ranges probed until the index does not exist."""
    out = {}
    par = dut.OpenEye_Parallel
    for cx in range(16):
        try:
            par.gen_x[cx]
        except (AttributeError, IndexError, KeyError):
            break
        for cy in range(16):
            try:
                pc = par.gen_x[cx].gen_y[cy].OpenEye_Cluster.pe_cluster
            except (AttributeError, IndexError, KeyError):
                break
            for x in range(16):
                try:
                    pc.gen_X[x]
                except (AttributeError, IndexError, KeyError):
                    break
                for y in range(16):
                    try:
                        out[(cx, cy, x, y)] = pc.gen_X[x].gen_Y[y].pe
                    except (AttributeError, IndexError, KeyError):
                        break
    return out


class PeRecord:
    def __init__(self):
        self.state = 0
        self.open = None            # current pass: dict
        self.valid_since = None     # cycle of the last rising edge of values_valid
        self.passes = []            # per pass: [start, wait_entry, bubbles, beats, empty]
        self.gaps = Counter()
        self.startup = Counter()
        self.tail = Counter()
        self.beats_outside = 0      # beats while no pass is open (should stay 0)

    def on_state(self, cycle, new):
        old, self.state = self.state, new
        if old == 0 and new in (1, 9):
            self.open = {"start": cycle, "empty": new == 9, "wait": None, "runs": []}
        elif new == 7 and self.open is not None:
            self.open["wait"] = cycle
        elif new == 8 and self.open is not None:
            self.close(cycle)

    def on_valid(self, cycle, v):
        if v == 1 and self.valid_since is None:
            self.valid_since = cycle
        elif v != 1 and self.valid_since is not None:
            run = (self.valid_since, cycle)          # beats in [start, end)
            self.valid_since = None
            if self.open is not None:
                self.open["runs"].append(run)
            else:
                self.beats_outside += run[1] - run[0]

    def close(self, cycle):
        p, self.open = self.open, None
        if self.valid_since is not None:             # still high at SEND_PSUM entry: cut the run here
            p["runs"].append((self.valid_since, cycle))
            self.valid_since = cycle
        runs = p["runs"]
        wait = p["wait"] if p["wait"] is not None else cycle
        if not runs:
            self.passes.append([p["start"], wait, 0, 0, int(p["empty"])])
            return
        beats = sum(b - a for a, b in runs)
        first, last = runs[0][0], runs[-1][1] - 1
        bubbles = (last - first + 1) - beats
        for (a0, b0), (a1, _) in zip(runs, runs[1:]):
            self.gaps[a1 - b0] += 1
        self.startup[first - p["start"]] += 1
        self.tail[wait - (last + 1)] += 1
        self.passes.append([p["start"], wait, bubbles, beats, int(p["empty"])])


async def watch(sig, rec, handler, period):
    while True:
        await sig.value_change
        v = _int(sig)
        handler(rec, get_sim_time("step") // period, v)


@cocotb.test()
async def probe_test(dut):
    pes = _pes(dut)
    period = get_sim_steps(int(os.environ["CLOCK_LEN"]), os.environ["CLOCK_UNIT"])
    recs = {k: PeRecord() for k in pes}
    layer_starts = []          # absolute cycle of every entry of the main FSM into GET_PARAMETERS (1), as the profiler
    last_main = {"v": None}

    def on_main(_, c, v):
        if v == 1 and last_main["v"] != 1:
            layer_starts.append(c)
        last_main["v"] = v
    cocotb.start_soon(watch(dut.fsm_current_state, None, on_main, period))
    for k, pe in pes.items():
        cocotb.start_soon(watch(pe.current_state_computing, recs[k],
                                lambda r, c, v: r.on_state(c, v if v is not None else r.state), period))
        cocotb.start_soon(watch(pe.values_valid, recs[k], lambda r, c, v: r.on_valid(c, v), period))
    try:
        await tb.start_test_fpga.func(dut)
    finally:
        out = {"period_steps": period, "layer_starts": layer_starts, "pes": {}}
        for k, r in recs.items():
            out["pes"][",".join(map(str, k))] = {
                "passes": r.passes, "gaps": dict(r.gaps), "startup": dict(r.startup), "tail": dict(r.tail),
                "beats_outside": r.beats_outside, "open_at_end": r.open is not None}
        with open("bubbles.json", "w") as f:
            json.dump(out, f)
