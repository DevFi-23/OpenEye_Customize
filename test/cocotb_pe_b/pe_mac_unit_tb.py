# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""cocotb testbench of hdl/pe_mac_unit.v (step S2.1, doc/experiments/2026-12-01_s2_1_pe_mac_unit.md).

A schedule of cycles is generated in Python (passes of beats, then a read-out, as the PE control will drive the
block) together with the expected outputs from a reference model: every product of a lane-enabled beat is added
once to its (lane, address); a read-out word is psum_data_i plus the sum over the lanes of the values of the pass
(0 for an address the pass never wrote). The DUT is driven at the falling edge and sampled there; for a read in
cycle t, psum_enable_o and psum_data_o are checked in cycle t + L (L = 3 for 1 or 2 lanes, 4 for 4 lanes: SPad read,
lane adder, adder tree stages), busy_o in every cycle, and (white box) that no psum SPad is read and written at one
address in the same cycle (RAM_DP_generic only prints an error for that).

Pass address patterns (environment PATTERNS, comma separated; default all):
  same    every beat of a lane on one address (read-after-write distance 1 in every cycle, bug #46)
  narrow  addresses drawn from 2..4 values (distances 1, 2, 3 mixed, A B A)
  dense   address k * PM + p for the k-th beat of an activation, cfg_wpc beats per activation (pe_b dense mode)
  wide    any address of the SPad
Beats get random gaps (valid low), lanes random enables, operands random int8 with the extremes. Some passes read
out with a minimal gap after the last beat (2 idle cycles), some idle PEs pass psums through (read-out while clear_i
is high). psum_ready_i drops at random in some read-outs (the word is lost, as in PE.v).
Environment: SEED, PASSES, PATTERNS."""
import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge


def _env_int(name, default):
    return int(os.environ.get(name, default))


class Model:
    def __init__(self, lanes, words, width):
        self.lanes, self.words, self.mask = lanes, words, (1 << width) - 1
        self.clear()

    def clear(self):
        self.acc = [[0] * self.words for _ in range(self.lanes)]

    def beat(self, iact, wghts, addrs, lane_en):
        for p in range(self.lanes):
            if lane_en[p]:
                self.acc[p][addrs[p]] = (self.acc[p][addrs[p]] + wghts[p] * iact) & self.mask

    def word(self, addr, psum_in):
        return (psum_in + sum(self.acc[p][addr] for p in range(self.lanes))) & self.mask


def idle_cycle(lanes, clear, rd=False, psum_in=0, ready=1):
    return {"clear": clear, "valid": 0, "iact": 0, "wght": [0] * lanes, "addr": [0] * lanes,
            "lane_en": [0] * lanes, "rd": int(rd), "psum_en": int(rd), "psum_in": psum_in, "ready": ready}


def int8(rng):
    return rng.choice([-128, 127, 0, rng.randint(-128, 127), rng.randint(-128, 127), rng.randint(-128, 127)])


def make_schedule(rng, lanes, words, width, passes, patterns, latency):
    """Cycle list and, per cycle index, the expected (psum_enable_o, psum_data_o or None) `latency` cycles later."""
    model = Model(lanes, words, width)
    cycles, expect = [], {}
    stats = {"beats": 0, "reads": 0, "passthrough_reads": 0}

    def readout(n, clear, drop_ready):
        for k in range(n):
            psum_in = rng.randint(0, (1 << width) - 1)
            ready = 0 if (drop_ready and rng.random() < 0.25) else 1
            t = len(cycles)
            cycles.append(idle_cycle(lanes, clear, rd=True, psum_in=psum_in, ready=ready))
            expect[t + latency] = (ready, model.word(k, psum_in) if ready else None)
            stats["reads"] += 1
            stats["passthrough_reads"] += int(clear)

    for _ in range(passes):
        # idle PE: clear the pass bitmap; sometimes pass psums through (all addresses unused)
        model.clear()
        for _ in range(rng.randint(1, 3)):
            cycles.append(idle_cycle(lanes, clear=1))
        if rng.random() < 0.3:
            readout(rng.randint(1, words), clear=1, drop_ready=False)
            cycles.append(idle_cycle(lanes, clear=1))
        # compute: beats
        pattern = rng.choice(patterns)
        n_beats = rng.randint(1, 40)
        gap_p = rng.choice([0.0, 0.0, 0.15, 0.4])
        lane_p = rng.choice([1.0, 1.0, 0.8])
        fixed = [rng.randrange(words) for _ in range(lanes)]
        narrow = [rng.sample(range(words), rng.randint(2, min(4, words))) for _ in range(lanes)]
        wpc = rng.randint(1, max(1, words // lanes))
        for k in range(n_beats):
            while rng.random() < gap_p:
                cycles.append(idle_cycle(lanes, clear=0))
            if pattern == "same":
                addrs = fixed
            elif pattern == "narrow":
                addrs = [rng.choice(narrow[p]) for p in range(lanes)]
            elif pattern == "dense":
                addrs = [((k % wpc) * lanes + p) % words for p in range(lanes)]
            else:
                addrs = [rng.randrange(words) for _ in range(lanes)]
            lane_en = [int(rng.random() < lane_p) for _ in range(lanes)]
            iact = int8(rng)
            wghts = [int8(rng) for _ in range(lanes)]
            cycles.append({"clear": 0, "valid": 1, "iact": iact, "wght": wghts, "addr": addrs, "lane_en": lane_en,
                           "rd": 0, "psum_en": 0, "psum_in": 0, "ready": 1})
            model.beat(iact, wghts, addrs, lane_en)
            stats["beats"] += 1
        # drain: at least 2 empty cycles before the first read (the last beat writes 2 cycles after it)
        for _ in range(rng.choice([2, 2, 3, 5])):
            cycles.append(idle_cycle(lanes, clear=0))
        readout(rng.randint(1, words), clear=0, drop_ready=rng.random() < 0.3)
        cycles.append(idle_cycle(lanes, clear=1))
    for _ in range(6):
        cycles.append(idle_cycle(lanes, clear=1))
    return cycles, expect, stats


def _bits(value, width):
    return value & ((1 << width) - 1)


@cocotb.test()
async def test_random(dut):
    lanes = int(dut.PARALLEL_MACS.value)
    words = int(dut.PSUM_ADDR.value)
    width = int(dut.DATA_PSUM_BITWIDTH.value)
    wb, ab = int(dut.DATA_WGHT_BITWIDTH.value), (words - 1).bit_length()
    seed = _env_int("SEED", 1)
    patterns = os.environ.get("PATTERNS", "same,narrow,dense,wide").split(",")
    rng = random.Random(seed)
    latency = 2 + max(1, (lanes - 1).bit_length())      # SPad read, lane adder, adder tree stages
    cycles, expect, stats = make_schedule(rng, lanes, words, width, _env_int("PASSES", 40), patterns, latency)

    cocotb.start_soon(Clock(dut.clk_i, 10, unit="ns").start())
    for name in ("clear_i", "beat_valid_i", "beat_iact_i", "beat_wght_i", "beat_addr_i", "beat_lane_en_i", "rd_en_i",
                 "psum_data_i", "psum_enable_i", "psum_ready_i"):
        getattr(dut, name).value = 0
    dut.rst_ni.value = 0
    for _ in range(3):
        await RisingEdge(dut.clk_i)
    dut.rst_ni.value = 1

    in_flight = []          # cycles of lane-enabled beats, for busy_o
    errors, checked = [], 0
    for t in range(len(cycles) + latency + 1):
        await FallingEdge(dut.clk_i)
        # outputs of cycle t
        en = int(dut.psum_enable_o.value)
        want = expect.get(t, (0, None))
        if en != want[0]:
            errors.append(f"cycle {t}: psum_enable_o {en}, expected {want[0]}")
        elif en:
            got = dut.psum_data_o.value
            if not got.is_resolvable:
                errors.append(f"cycle {t}: psum_data_o not resolvable ({got})")
            elif int(got) != want[1]:
                errors.append(f"cycle {t}: psum_data_o {int(got)}, expected {want[1]}")
            checked += 1
        for p in range(lanes):      # white box: a psum SPad read and write of one address in one cycle (RAM_DP_generic)
            spad = dut.gen_lane[p].psum_spad
            if int(spad.re_i.value) and int(spad.we_i.value) and int(spad.addr_r_i.value) == int(spad.addr_w_i.value):
                errors.append(f"cycle {t}: lane {p} psum SPad read and write of address {int(spad.addr_w_i.value)}")
        busy_want = int(any(c in in_flight for c in (t - 1, t - 2)))
        if int(dut.busy_o.value) != busy_want:
            errors.append(f"cycle {t}: busy_o {int(dut.busy_o.value)}, expected {busy_want}")
        if len(errors) > 20:
            break
        # inputs of cycle t
        c = cycles[t] if t < len(cycles) else idle_cycle(lanes, clear=1)
        dut.clear_i.value = c["clear"]
        dut.beat_valid_i.value = c["valid"]
        dut.beat_iact_i.value = _bits(c["iact"], int(dut.DATA_IACT_BITWIDTH.value))
        dut.beat_wght_i.value = sum(_bits(w, wb) << (p * wb) for p, w in enumerate(c["wght"]))
        dut.beat_addr_i.value = sum(a << (p * ab) for p, a in enumerate(c["addr"]))
        dut.beat_lane_en_i.value = sum(e << p for p, e in enumerate(c["lane_en"]))
        dut.rd_en_i.value = c["rd"]
        dut.psum_enable_i.value = c["psum_en"]
        dut.psum_ready_i.value = c["ready"]
        dut.psum_data_i.value = c["psum_in"]
        if c["valid"] and any(c["lane_en"]):
            in_flight.append(t)
    dut._log.info("seed %d: %d cycles, %d beats, %d reads (%d pass-through), %d words checked",
                  seed, len(cycles), stats["beats"], stats["reads"], stats["passthrough_reads"], checked)
    assert not errors, "\n".join(errors)
    assert checked > 0
