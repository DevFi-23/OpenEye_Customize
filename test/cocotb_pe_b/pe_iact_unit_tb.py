# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""cocotb testbench of hdl/pe_iact_unit.v (step S2.2, doc/experiments/2026-12-01_s2_2_pe_iact_unit.md).

Each pass: the activations of the pass (C0 x addr_max positions, a share of them zero) are loaded through the
unchanged data_pipeline_iact as the cluster sends them (a transfer word of PARALLEL_MACS slots, held one cycle per
slot, random gaps between words, padded with zeros; with C0 = 1 one activation per word and cycle); then load_clear_i for one cycle (PE.v: compute_pe), pass_start_i
in the next cycle, and the token stream is consumed. Expected tokens: sparse, every non-zero position in order as
(value, column = position); dense, every position. tok_last_o on the last one only; nothing after it.

Consumer (tok_ready_i): always ready; random; or like the weight block, one token every wpc cycles. With an always
ready consumer the timing is checked too: first token in cycle pass_start + 2 (sparse) / + 1 (dense), then one token
per cycle. Some passes load the next pass's activations as soon as the last token is visible (all SPad reads done)
while the consumer is still taking the earlier ones. busy_o must fall within 2 cycles after the last token.
PASS_OVERLAP = 1 (two banks, doc/experiments/2026-12-23_p2_design.md): the next pass is loaded from any cycle after
pass_start + 2 on, whatever the reads of the current pass; the tokens and their timing must not notice. Sparse passes
then go up to 16 positions (N is the writer's count, not the 4-bit address SPad entry of bug #53).
Environment: SEED, PASSES."""
import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer


def _env_int(name, default):
    return int(os.environ.get(name, default))


def _u8(v):
    return v & 0xFF


@cocotb.test()
async def test_random(dut):
    sparse = int(dut.IACT_SPARSITY_EN.value) == 1
    trans = int(dut.TRANS_BITWIDTH_IACT.value)
    slot_w = 12 if sparse else 8
    slots = trans // slot_w
    banks = int(dut.PASS_OVERLAP.value) != 0
    seed = _env_int("SEED", 1)
    rng = random.Random(seed)

    cocotb.start_soon(Clock(dut.clk_i, 10, unit="ns").start())
    for name in ("load_data_i", "load_enable_i", "load_clear_i", "cfg_c0_i", "cfg_iact_addr_max_i", "cfg_x_line_rep_i",
                 "pass_start_i", "tok_ready_i"):
        getattr(dut, name).value = 0
    dut.sparse_i.value = 1            # the layer's format = the build's (runtime formats: pe_b bench)
    dut.rst_ni.value = 0
    for _ in range(3):
        await RisingEdge(dut.clk_i)
    dut.rst_ni.value = 1

    cycle = 0
    errors = []
    stats = {"passes": 0, "tokens": 0, "empty": 0, "timed": 0, "during": 0, "full": 0}

    async def step(**inputs):
        """Drive the inputs of one cycle (at the falling edge), return the outputs of that cycle after they settle."""
        nonlocal cycle
        await FallingEdge(dut.clk_i)
        for k, v in inputs.items():
            getattr(dut, k).value = v
        await Timer(1, unit="ns")
        out = {"valid": int(dut.tok_valid_o.value), "busy": int(dut.busy_o.value)}
        if out["valid"]:
            out.update(value=int(dut.tok_value_o.value), col=int(dut.tok_col_o.value), last=int(dut.tok_last_o.value))
        if cycle < _env_int("DEBUG_CYCLES", 0):
            dut._log.info("c%d in %s out %s active %s n_valid %s n_now %s rd_ptr %s inflight %s occ %s words %s",
                          cycle, inputs, out, dut.active.value, dut.n_valid.value, dut.n_now.value, dut.rd_ptr.value,
                          dut.inflight.value, dut.occ.value, dut.data_words_o.value)
        cycle += 1
        return out

    def make_pass():
        # Sparse: at most 15 positions. With 16 the writer (data_pipeline_iact, unchanged) adds the last group
        # boundary in 4 bits (12 + 4 = 0) and counts positions 13-15 into a fifth address SPad entry, so N from
        # entry addr_max - 1 misses them; PE.v reads N from the same entry (doc/experiments/2026-12-01_s2_2_...).
        limit = 15 if sparse and not banks else 16
        while True:
            c0, amax = rng.randint(1, 5), rng.randint(1, 4)
            if c0 * amax <= limit:
                break
        zero_p = rng.choice([0.0, 0.3, 0.7, 1.0])
        values = [0 if rng.random() < zero_p else rng.choice([v for v in range(-128, 128) if v != 0])
                  for _ in range(c0 * amax)]
        return c0, amax, values

    def load_words(values, c0):
        """Transfer words and the cycles each is held. With C0 = 1 data_pipeline_iact reads slot 0 of every cycle
        (first_spad_max_i == 1 keeps its slot counter at 0), so each word carries one activation for one cycle."""
        per_word = 1 if c0 == 1 else slots
        padded = values + [0] * (-len(values) % per_word)
        return [(sum(_u8(padded[i + k]) << (k * slot_w) for k in range(per_word)), per_word)
                for i in range(0, len(padded), per_word)]

    async def load(values, c0, ready_fn, sink):
        """Send the transfer words of `values`; the consumer keeps running (tokens of the earlier pass go to sink)."""
        for word, hold in load_words(values, c0):
            for _ in range(rng.choice([0, 0, 1, 3])):
                sink(await step(load_enable_i=0, tok_ready_i=ready_fn()), ready_fn)
            for _ in range(hold):
                sink(await step(load_enable_i=1, load_data_i=word, tok_ready_i=ready_fn()), ready_fn)
        sink(await step(load_enable_i=0, load_data_i=0, tok_ready_i=ready_fn()), ready_fn)

    # A tiny model of the consumer: the policy decides tok_ready_i for each cycle; accepted tokens are collected.
    got, accepted_at, last_ready = [], [], {"v": 0}

    def make_ready(policy):
        state = {"wait": 0}

        def ready():
            if policy == "always":
                r = 1
            elif policy == "random":
                r = int(rng.random() < 0.5)
            else:                                  # wpc k: one token, then k-1 cycles not ready
                r = int(state["wait"] == 0)
            last_ready["v"] = r
            return r

        def accepted():
            if policy.startswith("wpc"):
                state["wait"] = int(policy[3:]) - 1

        def tick():
            if policy.startswith("wpc") and state["wait"] > 0 and not last_ready["v"]:
                state["wait"] -= 1
        return ready, accepted, tick

    pending = make_pass()
    c0, amax, values = pending
    dut.cfg_c0_i.value = c0
    dut.cfg_iact_addr_max_i.value = amax

    def sink_none(out, _ready_fn):
        pass

    await load(values, c0, lambda: 0, sink_none)
    for p in range(_env_int("PASSES", 60)):
        c0, amax, values = pending
        expected = [(_u8(v), pos) for pos, v in enumerate(values) if v != 0 or not sparse]
        policy = rng.choice(["always", "always", "random", "wpc2", "wpc3", "wpc8"])
        ready, on_accept, tick = make_ready(policy)
        overlap = rng.random() < (0.8 if banks else 0.4)
        load_from = rng.choice([1, 1, 2, 3, 5, 9])       # two banks: load after this many cycles of the pass
        got.clear()
        accepted_at.clear()
        for _ in range(rng.randint(0, 2)):
            await step(tok_ready_i=0)
        await step(load_clear_i=1, tok_ready_i=0)                 # PE.v: compute_pe in IDLE
        s = cycle

        def sink(out, ready_fn):
            if out["valid"] and last_ready["v"]:
                got.append((out["value"], out["col"], out["last"]))
                accepted_at.append(cycle - 1)
                on_accept()
            tick()

        sink(await step(load_clear_i=0, pass_start_i=1, tok_ready_i=ready()), ready)
        # the next pass: its configuration is set when its data is loaded (the writer groups by C0)
        nxt = make_pass()
        loaded_next = False
        guard = 0
        while (not expected or not got or got[-1][2] != 1) and guard < 400:
            out = await step(pass_start_i=0, tok_ready_i=ready())
            sink(out, ready)
            guard += 1
            if not expected and guard > 4:
                break
            if banks and overlap and not loaded_next and guard >= load_from:
                # two banks: load the next pass while this one is read
                stats["during"] += int(not got or got[-1][2] != 1)
                dut.cfg_c0_i.value, dut.cfg_iact_addr_max_i.value = nxt[0], nxt[1]
                await load(nxt[2], nxt[0], ready, sink)
                loaded_next = True
            if not banks and overlap and not loaded_next and out["valid"] and out.get("last") == 1 \
                    and not last_ready["v"]:
                # the last token is visible but not taken yet: every SPad read of this pass is done; load the next
                # pass while the consumer goes on
                dut.cfg_c0_i.value, dut.cfg_iact_addr_max_i.value = nxt[0], nxt[1]
                await load(nxt[2], nxt[0], ready, sink)
                loaded_next = True
        # after the last token: busy_o falls within 2 cycles
        busy = [(await step(tok_ready_i=0))["busy"] for _ in range(3)]
        if busy[1] or busy[2]:
            errors.append(f"pass {p}: busy_o still high after the last token ({busy})")
        want = [(v, pos, int(i == len(expected) - 1)) for i, (v, pos) in enumerate(expected)]
        if got != want:
            errors.append(f"pass {p} (C0 {c0}, addr max {amax}, {policy}): tokens {got}, expected {want}")
        if policy == "always" and want and (banks or not overlap):
            first = 2 if sparse else 1
            times = [t - s for t in accepted_at]
            if times != list(range(first, first + len(want))):
                errors.append(f"pass {p}: token cycles after pass_start {times}, expected from {first} one per cycle")
            stats["timed"] += 1
        stats["passes"] += 1
        stats["tokens"] += len(got)
        stats["empty"] += int(not want)
        stats["full"] += int(len(want) == 16)
        if not loaded_next:
            dut.cfg_c0_i.value, dut.cfg_iact_addr_max_i.value = nxt[0], nxt[1]
            await load(nxt[2], nxt[0], lambda: 0, sink_none)
        pending = nxt
        if len(errors) > 10:
            break
    dut._log.info("seed %d (%s, %d bank%s): %d passes, %d tokens, %d empty passes, %d passes timed, %d loaded during the "
                  "reads of the previous pass, %d with 16 tokens", seed, "sparse" if sparse else "dense", 1 + banks,
                  "s" * banks, stats["passes"], stats["tokens"], stats["empty"], stats["timed"], stats["during"],
                  stats["full"])
    if banks:
        assert stats["during"] >= 10, "the test never loaded a pass during the previous one"
    assert not errors, "\n".join(errors)
