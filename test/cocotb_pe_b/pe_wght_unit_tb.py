# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""cocotb testbench of hdl/pe_wght_unit.v (step S2.3, doc/experiments/2026-12-01_s2_3_pe_wght_unit.md).

Each pass: a weight matrix (C columns of M0 filters, a share of the weights zero) is encoded by the project's own
encoder (open_eye.conv_wght_encoding: encode_columns for CSC, encode_dense with raw mode for the raw / FC case) or,
with WGHT_SPARSITY_EN = 0, laid out densely (every column ceil(M0 / 2) words of two 8-bit weights), sent through the
unchanged data_pipeline_wght one word per cycle, then load_clear_i, pass_start_i, and tokens {value, column, last}:
CSC every column in order or a random subset in order (activation zeros), dense every column.

Expected beats, in order: for every token, every word of its column (CSC: the encoded entries of the column, padded
to two; dense / raw: ceil(M0 / 2) words), with the token's activation; per lane the weight, and the filter of a
non-zero weight (CSC: running position, overhead + 1 per entry) as the psum address; dense: every lane < M0 enabled
with address 2k + p. Checked: the beat sequence, last_beat_o on the final beat (when the last column is not empty),
done_o after it.

Timing, when tokens are always available and run_i is high from pass_start: dense has no idle cycle between beats;
CSC has none when every column follows the one before (1-word columns included); otherwise an idle cycle is allowed
only where the column fetch needs two address SPad reads and the column before had fewer than two words, and two per
empty column. With run_i gated (rises 4 cycles after pass_start, as the PE control will do for PE.v's timing) the
first beat comes in the cycle after run_i rises.

PASS_OVERLAP = 2 (two banks): after most passes the next one keeps the format and M0 of the running one (a layer), and its
weights are written in the background from the second cycle after pass_start on, in any phase of the running pass; one in
four of these passes gets no weights and must read those of the previous pass again. Beats and timing as above.
Environment: SEED, PASSES."""
import math
import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

from open_eye import conv_wght_encoding as cwe


def _env_int(name, default):
    return int(os.environ.get(name, default))


def _u8(v):
    return v & 0xFF


def nonzero_int8(rng):
    return rng.choice([v for v in (-128, 127, 1, -1) + tuple(rng.randint(-128, 127) for _ in range(4)) if v != 0])


def column_words(column, mode):
    """Words of one column as [[value, overhead], [value, overhead]] (CSC: encoder entries; raw / dense: all weights)."""
    if mode == "csc":
        entries = cwe.column_entries(column)
    else:
        entries = [[v, 0] for v in column]
    if len(entries) % 2:
        entries.append([0, 0])
    return [[entries[i], entries[i + 1]] for i in range(0, len(entries), 2)]


def expected_beats(columns, tokens, mode, m0):
    beats = []
    for value, col, _ in tokens:
        pos = 0
        for k, word in enumerate(column_words(columns[col], mode)):
            lanes = []
            for p, (w, oh) in enumerate(word):
                if mode == "csc":
                    pos += oh
                    lanes.append((w, pos))
                    pos += 1
                else:
                    f = 2 * k + p
                    lanes.append((w, f if f < m0 else None))
            beats.append((value, lanes))
    return beats


@cocotb.test()
async def test_random(dut):
    sparse = int(dut.WGHT_SPARSITY_EN.value) == 1
    two_banks = int(dut.PASS_OVERLAP.value) >= 2
    seed = _env_int("SEED", 1)
    rng = random.Random(seed)
    lane_w = 12 if sparse else 8

    cocotb.start_soon(Clock(dut.clk_i, 10, unit="ns").start())
    for name in ("load_data_i", "load_enable_i", "load_clear_i", "cfg_m0_i", "cfg_raw_wght_i", "pass_start_i", "run_i",
                 "tok_valid_i", "tok_value_i", "tok_col_i", "tok_last_i"):
        getattr(dut, name).value = 0
    dut.csc_i.value = 1               # the layer's formats = the build's (runtime formats: pe_b bench)
    dut.iact_sparse_i.value = 1
    dut.rst_ni.value = 0
    for _ in range(3):
        await RisingEdge(dut.clk_i)
    dut.rst_ni.value = 1

    errors, stats = [], {"passes": 0, "beats": 0, "timed": 0, "raw": 0, "empty_cols": 0, "one_word": 0,
                         "during": 0, "kept": 0}
    cycle = 0
    background = []                   # weight words written while a pass is read: None or a word per cycle, None at the end

    async def step(**inputs):
        nonlocal cycle
        await FallingEdge(dut.clk_i)
        if background:
            word = background.pop(0)
            inputs.update(load_enable_i=int(word is not None), load_data_i=word or 0)
            stats["during"] += int(word is not None and int(dut.busy_o.value))
        for k, v in inputs.items():
            getattr(dut, k).value = v
        await Timer(1, unit="ns")
        out = {"ready": int(dut.tok_ready_o.value), "bv": int(dut.beat_valid_o.value),
               "done": int(dut.done_o.value), "lb": int(dut.last_beat_o.value)}
        if out["bv"]:
            wv, av, ev = int(dut.beat_wght_o.value), int(dut.beat_addr_o.value), int(dut.beat_lane_en_o.value)
            ab = len(dut.beat_addr_o) // 2
            out["beat"] = (int(dut.beat_iact_o.value),
                           [((wv >> (8 * p)) & 0xFF, (av >> (ab * p)) & ((1 << ab) - 1), (ev >> p) & 1)
                            for p in range(2)])
        cycle += 1
        return out

    def make_pass(mode, m0, kept=None):
        """A pass of format mode with random weights, or with those of `kept`; None if the encoder refuses them."""
        ncols = len(kept["columns"]) if kept else rng.randint(1, 15)
        zero_p = rng.choice([0.0, 0.3, 0.6, 0.9, 1.0]) if mode == "csc" else rng.choice([0.0, 0.3])
        columns = kept["columns"] if kept else \
            [[0 if rng.random() < zero_p else nonzero_int8(rng) for _ in range(m0)] for _ in range(ncols)]
        if kept:
            words = []
        elif mode == "csc":
            block = ncols * math.ceil(m0 / 2)
            try:
                words = cwe.encode_columns(columns, 2, block, block)
            except ValueError:
                return None                 # a column the format cannot hold (the encoder refuses it): skip the case
        else:
            words = [w for c in columns for w in column_words(c, mode)]
        stream = [sum((_u8(v) | (oh << 8 if sparse else 0)) << (lane_w * p) for p, (v, oh) in enumerate(w))
                  for w in words]
        # tokens: CSC all columns or a subset (activation zeros); dense every column
        if mode == "csc" and rng.random() < 0.5:
            cols = sorted(rng.sample(range(ncols), rng.randint(1, ncols)))
        else:
            cols = list(range(ncols))
        tokens = [(rng.randint(1, 255), c, int(i == len(cols) - 1)) for i, c in enumerate(cols)]
        want = expected_beats(columns, tokens, "csc" if mode == "csc" else "dense", m0)
        empty_cols = [c for c in cols if mode == "csc" and len(column_words(columns[c], "csc")) == 0]
        return {"mode": mode, "m0": m0, "ncols": ncols, "columns": columns, "stream": stream, "tokens": tokens,
                "want": want, "empty_cols": empty_cols}

    following = None                  # the next pass, written while the running one is read (two banks)
    for p_idx in range(_env_int("PASSES", 50)):
        current = following
        if current is None:
            mode = "dense" if not sparse else ("raw" if rng.random() < 0.25 else "csc")
            m0 = rng.randint(1, 16) if mode != "csc" else rng.choice([2, 4, 6, 8, 10, 12, 16, 3, 5])
            current = make_pass(mode, m0)
            if current is None:
                continue
            # load
            for w in current["stream"]:
                await step(cfg_m0_i=m0 % 64, cfg_raw_wght_i=int(mode == "raw"), load_enable_i=1, load_data_i=w)
            await step(load_enable_i=0, load_data_i=0)
        mode, m0, ncols, columns, tokens, want, empty_cols = (
            current[k] for k in ("mode", "m0", "ncols", "columns", "tokens", "want", "empty_cols"))
        while background:
            await step()
        for _ in range(rng.randint(1, 3)):
            await step()
        await step(load_clear_i=1)
        following = None
        if two_banks and rng.random() < 0.75:
            following = make_pass(mode, m0, kept=current if rng.random() < 0.25 else None)
            stats["kept"] += int(following is not None and not following["stream"])
        gated = rng.random() < 0.4
        fast = rng.random() < 0.7                           # tokens always available
        s = cycle
        got, beat_cycles, last_flags, done_at = [], [], [], None
        idx, delay = 0, 0
        await step(load_clear_i=0, pass_start_i=1, run_i=int(not gated))
        if following and following["stream"]:
            background[:] = [None] * rng.choice([0, 0, 1, 3, 8, 20]) + following["stream"] + [None]
        tok_first = s + (1 if not sparse else 2)            # the iact block's first token (dense +1, sparse +2)
        for t in range(600):
            avail = idx < len(tokens) and delay == 0 and cycle >= tok_first
            run = int(not gated or cycle >= s + 4)
            v, c, last = tokens[idx] if idx < len(tokens) else (0, 0, 0)
            out = await step(pass_start_i=0, run_i=run, tok_valid_i=int(avail), tok_value_i=v, tok_col_i=c,
                             tok_last_i=last)
            if out["bv"]:
                got.append(out["beat"])
                beat_cycles.append(cycle - 1)
                last_flags.append(out["lb"])
            if avail and out["ready"]:
                idx += 1
                delay = 0 if fast else rng.randint(0, 3)
            elif delay:
                delay -= 1
            if out["done"]:
                done_at = cycle - 1
                break
        await step(tok_valid_i=0, run_i=0)
        # compare beats
        tag = f"pass {p_idx} ({mode}, M0 {m0}, {ncols} cols, tokens {[c for _, c, _ in tokens]})"
        if len(got) != len(want):
            errors.append(f"{tag}: {len(got)} beats, expected {len(want)}")
        for i, (g, w) in enumerate(zip(got, want)):
            if g[0] != w[0]:
                errors.append(f"{tag} beat {i}: iact {g[0]}, expected {w[0]}")
                break
            bad = False
            for p, ((gw, ga, ge), (ww, wf)) in enumerate(zip(g[1], w[1])):
                if gw != _u8(ww):
                    bad = True
                elif sparse and ww != 0 and (ga != wf or not ge):        # CSC and raw: a weight's filter, lane on
                    bad = True
                elif not sparse and ((wf is not None) != bool(ge) or (wf is not None and ga != wf)):
                    bad = True
            if bad:
                errors.append(f"{tag} beat {i}: lanes {g[1]}, expected {w[1]}")
                break
        if done_at is None:
            errors.append(f"{tag}: done_o never rose")
        last_nonempty = not empty_cols or tokens[-1][1] not in empty_cols
        if got and last_nonempty and last_flags != [int(i == len(got) - 1) for i in range(len(got))]:
            errors.append(f"{tag}: last_beat_o {last_flags}")
        if got and done_at is not None and done_at <= beat_cycles[-1]:
            errors.append(f"{tag}: done_o at {done_at - s}, last beat at {beat_cycles[-1] - s}")
        # timing
        if got and fast:
            span = beat_cycles[-1] - beat_cycles[0] + 1
            idle = span - len(got)
            if mode != "csc":
                allowed = 0
            else:
                allowed, prev_col, prev_len = 0, None, None
                for _, c, _ in tokens:
                    n = len(column_words(columns[c], "csc"))
                    if n == 0:
                        allowed += 2
                    elif prev_len is not None and prev_col is not None and c != prev_col + 1 and c != 0 and prev_len < 2:
                        allowed += 1
                    if n:
                        prev_len = n
                    prev_col = c
            if idle > allowed:
                errors.append(f"{tag}: {idle} idle cycles between beats, {allowed} allowed")
            first_nonempty = mode != "csc" or len(column_words(columns[tokens[0][1]], "csc")) > 0
            if gated and first_nonempty and beat_cycles[0] != s + 5:
                errors.append(f"{tag}: first beat at +{beat_cycles[0] - s} with run_i from +4, expected +5")
            if not gated and not sparse and beat_cycles[0] != s + 2:
                errors.append(f"{tag}: dense first beat at +{beat_cycles[0] - s}, expected +2")
            stats["timed"] += 1
        stats["passes"] += 1
        stats["beats"] += len(got)
        stats["raw"] += int(mode == "raw")
        stats["empty_cols"] += len(empty_cols)
        stats["one_word"] += sum(1 for _, c, _ in tokens if mode == "csc" and len(column_words(columns[c], "csc")) == 1)
        for _ in range(rng.randint(1, 3)):
            await step()
        if len(errors) > 10:
            break
    dut._log.info("seed %d (%s): %d passes (%d raw), %d beats, %d timed, %d empty and %d one-word columns",
                  seed, "sparse" if sparse else "dense", stats["passes"], stats["raw"], stats["beats"], stats["timed"],
                  stats["empty_cols"], stats["one_word"])
    if two_banks:
        dut._log.info("%d weight words written while a pass was read, %d passes with kept weights", stats["during"],
                      stats["kept"])
        assert stats["during"] > 100 and stats["kept"] > 3, "the test never loaded a pass during another one"
    assert not errors, "\n".join(errors)
