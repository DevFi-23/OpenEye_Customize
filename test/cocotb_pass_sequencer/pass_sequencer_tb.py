# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Testbench of hdl/pass_sequencer.v (stage PA1 of P2, doc/experiments/2026-12-23_p2_design.md section 4.2).

Random layers: cluster rows per kernel, weights sent for every pass or once, 1-8 passes, and layers without overlapped
passes. In every pass the activation burst, the weight burst and the rise of psum_transmitted come in any order and with
any distance; a burst may pause for up to 2 * needed_y_cls cycles. Every cycle start_o and pass_start_o are compared
with a model written from the rules of the module's header:
  start_o in the first cycle in which run_i is 1, both bursts of the pass ended at least 2 * needed_y_cls + 1 cycles ago
  (weights only in the first pass of a layer that sends them once) and psum_transmitted rose in an earlier cycle, all of
  it since the previous start; pass_start_o three cycles after start_o. Without overlap_i both stay 0.
Early start (early_i, stage PA2), half of the layers: from the second pass on, the condition on psum_transmitted is
replaced by pes_idle_i, which must be 1 in the cycle of start_o and must have been 0 since the previous start; it falls
some cycles after a start and rises again at any distance. In the other layers pes_idle_i moves too and has no effect.
Environment: SEED, LAYERS."""
import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge

INPUTS = ("layer_start_i", "overlap_i", "run_i", "iact_send_i", "wght_send_i", "wght_once_i", "psum_transmitted_i",
          "early_i", "pes_idle_i", "needed_y_cls_i")


def burst(rng, start, settle):
    """The cycles with a word of one burst that starts in cycle `start`; pauses of at most `settle` cycles."""
    cycles, t = [], start
    for _ in range(rng.choice([1, 2, 5, 12, 30])):
        cycles.append(t)
        t += 1 + (rng.randint(1, settle) if rng.random() < 0.15 else 0)
    return cycles


@cocotb.test()
async def test_random_layers(dut):
    rng = random.Random(int(os.environ.get("SEED", "1")))
    cocotb.start_soon(Clock(dut.clk_i, 10, unit="ns").start())
    for name in INPUTS:
        getattr(dut, name).value = 0
    dut.rst_ni.value = 0
    for _ in range(3):
        await RisingEdge(dut.clk_i)
    dut.rst_ni.value = 1
    starts, late = 0, {"iact": 0, "wght": 0, "psum": 0, "idle": 0, "run": 0}
    delayed = [0, 0, 0]                          # start_o of the last three cycles

    async def cycle(**inputs):
        """One clock cycle with these inputs (levels are kept); returns start_o."""
        await FallingEdge(dut.clk_i)
        for name, value in inputs.items():
            getattr(dut, name).value = value
        await ReadOnly()
        start, passed = int(dut.start_o.value), int(dut.pass_start_o.value)
        assert passed == delayed[0], f"pass_start_o {passed}, start_o three cycles ago {delayed[0]}"
        delayed.pop(0)
        delayed.append(start)
        return start

    for layer in range(int(os.environ.get("LAYERS", "60"))):
        y_cls, once, overlap = rng.randint(1, 3), int(rng.random() < 0.4), int(rng.random() < 0.85)
        settle, early = 2 * y_cls, int(rng.random() < 0.5)
        delayed[:] = [0, 0, 0] if layer == 0 else delayed
        for _ in range(4):
            await cycle()                        # let a pending pass_start_o out
        for _ in range(rng.randint(2, 4)):       # the configuration; the send lines and psum_transmitted are quiet
            assert not await cycle(layer_start_i=1, overlap_i=overlap, wght_once_i=once, needed_y_cls_i=y_cls, run_i=0,
                                   early_i=early, pes_idle_i=1, psum_transmitted_i=0, iact_send_i=0, wght_send_i=0)
        await cycle(layer_start_i=0)
        psum = 0
        for number in range(rng.randint(1, 8)):
            i_first = rng.choice([0, 0, 1, 4, 20])
            iact = burst(rng, i_first, settle)
            wght = burst(rng, rng.choice([0, 1, 3, 25]), settle) if number == 0 or not once else []
            low, rise = 0, rng.choice([1, 2, 6, 15, 45])
            low = rng.randint(0, rise - 1)       # psum_transmitted falls here (still 1 from the previous pass) ...
            run_from = rng.choice([0, 3, 40]) if number == 0 else 0
            # ... and rises in cycle `rise`
            busy = rng.choice([1, 2, 2, 5])      # the PEs are busy in the cycles busy..idle-1 (idle until then)
            idle = busy + rng.choice([1, 3, 10, 40])
            ready = {"iact": iact[-1] + settle + 1, "wght": wght[-1] + settle + 1 if wght else 0, "psum": rise + 1,
                     "run": run_from}
            if early and number:
                ready["idle"] = idle
                del ready["psum"]
            expected = max(ready.values())
            t = 0
            while True:
                psum = 0 if low <= t < rise else 1 if t >= rise else psum
                start = await cycle(iact_send_i=int(t in iact), wght_send_i=int(t in wght), psum_transmitted_i=psum,
                                    pes_idle_i=int(early and not number or not busy <= t < idle),
                                    run_i=int(t >= run_from))
                assert start == int(overlap and t == expected), \
                    f"layer {layer} pass {number} cycle {t}: start_o {start}, expected in cycle {expected} {ready}"
                if t == expected:
                    break
                t += 1
            starts += overlap
            for name in late:
                late[name] += int(overlap and ready.get(name) == expected)
        for _ in range(rng.randint(0, 6)):       # after the last pass: nothing more to start
            assert not await cycle(run_i=0, iact_send_i=0, wght_send_i=0)
    dut._log.info("%d passes started; last condition met: %s", starts, late)
    assert starts > 100 and min(late["iact"], late["wght"], late["psum"], late["idle"]) > 10
