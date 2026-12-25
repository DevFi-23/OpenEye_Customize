# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Test of the whole PE pe_b against a Python model (step D, doc/experiments/2026-12-02_pe_b_default.md), bench
tb_pe_b.v. It replaces the side-by-side test of step S2.4 (pe_equiv_tb.py, PE.v next to pe_b), whose stimulus it
keeps; PE.v was removed in step D.

The PE is driven as a cluster drives it:
  * a layer: the configuration stream (3 words: M0, C0, iact addr max, x line repetitions, raw weights), then passes;
  * a pass's data: activations (C0 x addr max positions, a share zero; a word of two slots held two cycles, one
    activation per word and cycle when C0 = 1) and weights (CSC from the project's encoder conv_wght_encoding,
    sometimes with FILLER words after the block; raw / FC passes with the dense layout and the raw bit; dense weights:
    two 8-bit weights per word), one word per cycle, iacts or weights first, random gaps;
  * compute_i; the next pass's data is loaded once the ready signals are up (WAIT_TO_SEND_PSUM, or an empty pass after
    its hold); the read-out (psum_enable_i for M0 cycles, random psum_data_i) starts 5 to 15 cycles after WAIT;
    sometimes the next compute_i comes during the read-out (compute_pending), sometimes an idle PE passes psums through.
Checked:
  * every read-out word against the model (psum_data_i + sum of activation x weight per filter);
  * per pass (s = the cycle of state LOADING_1, L = the last beat, values_valid): the beats are exactly the words of
    the tokens' columns; idle cycles between the first and the last beat at most the S2.3 model (CSC: one after a
    1-word column that the next column does not follow; dense weights: none); first beat at s + FIRST_BEAT[mode];
    WAIT (state 7) at L + 1, or L - 1 with dense activations and dense weights (PE.v's dense FSM timing); psum_ready
    (psum_select) rises at L + 2; iact / weight ready low from s until WAIT (CSC: the iact ready may rise one cycle
    earlier, PE.v's early ready);
  * an empty pass (sparse activations, all zero) keeps the ready signals low for 16 cycles or until the read-out.
Modes (IACT_SPARSITY_EN, WGHT_SPARSITY_EN): (1, 1), (0, 0), (1, 0) (step S3, doc/experiments/2026-12-02_s3_mixed.md:
sparse activations, dense weights; first beat s + 4, the column of a token is registered before it is read) and
(0, 1) (dense activations, CSC weights, allowed since 2026-12-05; CSC timing). With SPARSITY_RUNTIME_EN = 1
(doc/experiments/2026-12-05_runtime_sparsity.md) each layer picks its own formats among those the build can read
(configuration stream: C0 word bit 8 = dense activations, M0 word bit 8 = dense weights) and every check above uses
the layer's formats; the words keep the build's widths (12-bit lanes and slots on a (1, 1) build).
PASS_OVERLAP = 1 (stage PA1 of P2, doc/experiments/2026-12-23_p2_design.md): three layers of four set bit 7 of the M0
word. Their next activations arrive from 3 cycles after the start pulse on, in any phase of the running pass (weights
still wait for the weight ready); the iact ready must never fall, the weight ready falls only in passes that compute,
every other check stays, and no start pulse comes before the PE is idle (pass_sequencer's rule). Sparse layers of such a
build go up to 16 positions.
PASS_OVERLAP = 2 (stage PA2): in such a layer the next weights arrive in the background as well, next to the activations,
and the weight ready must not fall either; some layers send their weights for the first pass only. The next pass starts
as early as in the first cycle after the PE became idle. In every build free_next_o (idle in the next cycle unless a pass
starts now) is compared with the state of the next cycle.
Environment: SEED, LAYERS; DEBUG_LAYERS=1 logs the layer configurations.
"""
import math
import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

from open_eye import conv_wght_encoding as cwe

INPUTS = ("iact_data_i", "iact_enable_i", "wght_data_i", "wght_enable_i", "psum_data_i", "psum_enable_i",
          "psum_ready_i", "compute_i", "enable_stream_i", "data_stream_i")
# first beat after s (the LOADING_1 cycle), by (iact sparse, weight sparse)
FIRST_BEAT = {(1, 1): 5, (0, 0): 2, (1, 0): 4, (0, 1): 5}
EMPTY_HOLD = 16


def _env_int(name, default):
    return int(os.environ.get(name, default))


def _u8(v):
    return v & 0xFF


class Bench:
    def __init__(self, dut, isp, wsp, rng):
        self.dut, self.isp, self.wsp, self.rng = dut, isp, wsp, rng
        self.lisp, self.lwsp = isp, wsp           # formats of the current layer (runtime formats: per layer)
        self.cycle, self.errors, self.pass_idx = 0, [], -1
        self.expect = {}                          # cycle -> expected psum_data_o (model)
        self.checked = 0
        self.timing = {}                          # pass -> observations
        self.pe_pass = -1                         # passes the PE has started (RUN or EMPTY)
        self.last_state = 0
        self.prev = {"iact_ready": 1, "wght_ready": 1, "psum_ready": 1}
        self.overlap = 0                          # the layer's passes overlap (PASS_OVERLAP builds)
        self.banks = 0                            # PASS_OVERLAP
        self.iact_queue = []                      # iact words sent in the background: None or a word per cycle
        self.wght_queue = []                      # the same for the weights (PASS_OVERLAP = 2)
        self.during = 0                           # activation words that arrived while the PE computed
        self.wght_during = 0
        self.quiet = 99                           # cycles since the last activation or weight word
        self.free_next = None                     # free_next_o of the last cycle

    def state(self):
        return int(self.dut.pe.current_state_computing.value)

    async def step(self, **inputs):
        dut = self.dut
        await FallingEdge(dut.clk_i)
        if self.iact_queue:
            assert "iact_enable_i" not in inputs
            word = self.iact_queue.pop(0)
            if word is not None:
                inputs.update(iact_enable_i=1, iact_data_i=word)
                self.during += int(self.last_state in range(1, 7))
        if self.wght_queue:
            assert "wght_enable_i" not in inputs
            word = self.wght_queue.pop(0)
            if word is not None:
                inputs.update(wght_enable_i=1, wght_data_i=word)
                self.wght_during += int(self.last_state in range(1, 7))
        self.quiet = 0 if "iact_enable_i" in inputs or "wght_enable_i" in inputs else self.quiet + 1
        for name in INPUTS:
            getattr(dut, name).value = inputs.get(name, 1 if name == "psum_ready_i" else 0)
        await Timer(1, unit="ns")
        st = self.state()
        if self.free_next is not None and st not in ((0, 1, 9) if self.free_next else range(1, 10)):
            self.errors.append(f"cycle {self.cycle}: state {st} after free_next_o = {self.free_next}")
        self.free_next = int(dut.free_next.value)
        # the observations belong to the PE's own pass count (a pass started by a compute_i during the previous
        # read-out begins before the bench moves on)
        if (st == 1 and self.last_state != 1) or (st == 9 and self.last_state != 9):
            self.pe_pass += 1
            self.timing[self.pe_pass] = {"empty" if st == 9 else "s": self.cycle}
        t = self.timing.setdefault(self.pe_pass, {})
        if st == 7 and self.last_state != 7:
            t.setdefault("wait", self.cycle)
        self.last_state = st
        if int(dut.pe.values_valid.value):
            t["beats"] = t.get("beats", 0) + 1
            t.setdefault("first", self.cycle)
            t["last"] = self.cycle
        # ready / psum_ready: the cycles they rise and fall within the pass
        cur = {"iact_ready": int(dut.iact_ready.value), "wght_ready": int(dut.wght_ready.value),
               "psum_ready": int(dut.psum_ready.value)}
        for sig, v in cur.items():
            if v and not self.prev[sig]:
                t.setdefault(f"{sig}_rise", self.cycle)
            if not v and self.prev[sig]:
                t.setdefault(f"{sig}_fall", self.cycle)
        self.prev = cur
        if inputs.get("psum_enable_i"):
            t.setdefault("readout", self.cycle)
        if self.cycle in self.expect:
            want = self.expect.pop(self.cycle)
            en, data = int(dut.psum_enable.value), dut.psum_data.value
            if not (en and data.is_resolvable and int(data) == want):
                self.errors.append(f"cycle {self.cycle} pass {self.pass_idx}: psum_data {data} (enable {en}), "
                                   f"model {want}")
            self.checked += 1
        self.cycle += 1

    async def reset_and_prime(self):
        """Prime every SPad entry (16 activations, 16 weight columns, 192 weight words) with one load that is never
        computed, so that no SPad entry is X in simulation (kept from the S2.4 bench, where PE.v read past a pass)."""
        for word in (4, 4, 24):                          # amax 4, C0 4, M0 24
            await self.step(enable_stream_i=1, data_stream_i=word)
        await self.step()
        await self.load(self.make_pass(24, 4, 4, 0, nonzero=True))
        for _ in range(4):
            await self.step()

    # ----------------------------------------------------------------------------------------------------------
    def make_pass(self, m0, c0, amax, raw, nonzero=False, reuse=None):
        """reuse: a pass whose weights are kept (no weight stream)"""
        rng = self.rng
        positions = c0 * amax
        zero_p = 0.0 if nonzero else rng.choice([0.0, 0.0, 0.3, 0.6, 1.0])
        iacts = [0 if rng.random() < zero_p else rng.choice([v for v in range(-128, 128) if v != 0])
                 for _ in range(positions)]
        csc = self.lwsp and not raw
        wzero = 0.0 if nonzero else (rng.choice([0.0, 0.3, 0.6]) if csc else rng.choice([0.0, 0.3]))
        while reuse is None:
            columns = [[0 if rng.random() < wzero else rng.randint(-128, 127) for _ in range(m0)]
                       for _ in range(positions)]
            if not csc:
                block = positions * math.ceil(m0 / 2)
                words = cwe.encode_dense(columns, 2, block, block) if self.wsp else \
                    [[[c[2 * k + p] if 2 * k + p < m0 else 0, 0] for p in range(2)]
                     for c in columns for k in range(math.ceil(m0 / 2))]
                break
            block = positions * math.ceil(m0 / 2) + rng.choice([0, 0, 1, 2])
            try:
                words = cwe.encode_columns(columns, 2, block, block)
                break
            except ValueError:
                continue
        if reuse is not None:
            columns, words = reuse["columns"], []
        lane = 12 if self.wsp else 8
        wstream = [sum((_u8(v) | ((oh << 8) if self.wsp else 0)) << (lane * p) for p, (v, oh) in enumerate(w))
                   for w in words]
        slot = 12 if self.isp else 8
        per_word = 1 if c0 == 1 else 2
        padded = iacts + [0] * (-len(iacts) % per_word)
        istream = [(sum(_u8(padded[i + k]) << (k * slot) for k in range(per_word)), per_word)
                   for i in range(0, len(padded), per_word)]
        toks = [i for i, v in enumerate(iacts) if v != 0 or not self.lisp]
        if csc:
            lengths = [math.ceil(len(cwe.column_entries(c)) / 2) for c in columns]
        else:
            lengths = [math.ceil(m0 / 2)] * positions
        # S2.3 model of pe_wght_unit: CSC loses a cycle after a 1-word column when the next column does not follow it
        # (two address SPad reads), also in a raw layer, whose columns are fetched the same way; dense weights never
        idle = sum(1 for a, b in zip(toks, toks[1:]) if self.lwsp and lengths[a] == 1 and b != a + 1 and b != 0)
        info = {"cols": [(t, lengths[t]) for t in toks], "beats": sum(lengths[t] for t in toks), "idle": idle}
        model = [sum(iacts[c] * columns[c][f] for c in range(positions)) for f in range(m0)]
        return {"istream": istream, "wstream": wstream, "empty": self.lisp and not any(iacts), "info": info,
                "model": model, "columns": columns}

    def queue_iacts(self, p, gap):
        """Send the activations of p in the background, starting in the gap-th step from now."""
        assert not self.iact_queue
        self.iact_queue = [None] * gap + [word for word, hold in p["istream"] for _ in range(hold)]

    def queue_wghts(self, p, gap):
        assert not self.wght_queue
        self.wght_queue = [None] * gap + p["wstream"] if p["wstream"] else []

    async def load(self, p, kinds="iw"):
        rng = self.rng
        parts = [(k, s) for k, s in (("i", p["istream"]), ("w", p["wstream"])) if k in kinds]
        if rng.random() < 0.5:
            parts.reverse()
        for kind, stream in parts:
            for _ in range(rng.choice([0, 1, 3])):
                await self.step()
            if kind == "i":
                for word, hold in stream:
                    for _ in range(hold):
                        await self.step(iact_enable_i=1, iact_data_i=word)
            else:
                for word in stream:
                    await self.step(wght_enable_i=1, wght_data_i=word)
        await self.step()

    async def wait_state(self, states, limit=3000):
        for _ in range(limit):
            if self.state() in states:
                return True
            await self.step()
        self.errors.append(f"pass {self.pass_idx}: pe_b never reached state {states}")
        return False

    async def readout(self, n, compute_at=None, model=None):
        for k in range(n):
            psum_in = self.rng.randint(0, (1 << 20) - 1)
            add = model[k] if model is not None and k < len(model) else 0
            self.expect[self.cycle + 3] = (psum_in + add) & ((1 << 20) - 1)
            await self.step(psum_enable_i=1, psum_data_i=psum_in, compute_i=int(compute_at == k))
        await self.step()

    # ----------------------------------------------------------------------------------------------------------
    def check_pass(self, p, t, info, empty):
        mode = (self.lisp, self.lwsp)
        err = lambda msg: self.errors.append(f"pass {p} ({info['cols']}): {msg}")   # noqa: E731
        if self.overlap and "iact_ready_fall" in t:
            err(f"overlapped pass: iact_ready falls at {t['iact_ready_fall']}")
        if self.overlap and (empty or self.banks >= 2) and "wght_ready_fall" in t:
            err(f"overlapped pass: wght_ready falls at {t['wght_ready_fall']}")
        if empty:
            if "empty" not in t:
                err("all activations zero, but no empty pass (state 9)")
                return
            # low for EMPTY_HOLD cycles, or until the read-out starts (pe_ctrl S_EMPTY)
            for sig in ("iact_ready", "wght_ready"):
                rise = t.get(f"{sig}_rise")
                if rise is not None and rise - t["empty"] < EMPTY_HOLD and rise != t.get("readout", -9) + 1:
                    err(f"empty pass: {sig} high after {rise - t['empty']} cycles (< {EMPTY_HOLD}), read-out at "
                        f"{t.get('readout')}")
            return
        s = t.get("s")
        if s is None or "wait" not in t:
            err(f"no LOADING_1 / WAIT seen: {t}")
            return
        nb = t.get("beats", 0)
        if nb != info["beats"]:
            err(f"{nb} beats, the tokens' columns have {info['beats']} words")
        if not nb:
            return
        idle = t["last"] - t["first"] + 1 - nb
        if idle > info["idle"]:
            err(f"{idle} idle cycles, at most {info['idle']} expected")
        if t["first"] - s != FIRST_BEAT[mode]:
            err(f"first beat at s + {t['first'] - s}, expected s + {FIRST_BEAT[mode]}")
        last = t["last"]
        want_wait = last - 1 if mode == (0, 0) else last + 1
        if t["wait"] != want_wait:
            err(f"WAIT at L {t['wait'] - last:+d}, expected L {want_wait - last:+d}")
        if t.get("psum_ready_rise") != last + 2:
            err(f"psum_ready rises at {t.get('psum_ready_rise')}, expected L + 2 = {last + 2}")
        falling = ("iact_ready", "wght_ready")
        for sig in falling[self.banks:] if self.overlap else falling:
            if t.get(f"{sig}_fall") != s:
                err(f"{sig} falls at {t.get(f'{sig}_fall')}, expected s = {s}")
            rise = t.get(f"{sig}_rise")
            early = 1 if (sig == "iact_ready" and self.lwsp) else 0
            if rise is None or not (t["wait"] - early <= rise <= t["wait"]):
                err(f"{sig} rises at {rise}, expected WAIT {t['wait']}" + (" or one cycle before" if early else ""))


@cocotb.test()
async def test_pe_b(dut):
    isp = int(dut.IACT_SPARSITY_EN.value)
    wsp = int(dut.WGHT_SPARSITY_EN.value)
    runtime = int(dut.SPARSITY_RUNTIME_EN.value)
    banks = int(dut.PASS_OVERLAP.value)
    seed = _env_int("SEED", 1)
    rng = random.Random(seed)
    b = Bench(dut, isp, wsp, rng)
    b.banks = banks
    cocotb.start_soon(Clock(dut.clk_i, 10, unit="ns").start())
    for name in INPUTS:
        getattr(dut, name).value = 0
    dut.rst_ni.value = 0
    for _ in range(3):
        await RisingEdge(dut.clk_i)
    dut.rst_ni.value = 1
    stats = {"layers": 0, "passes": 0, "empty": 0, "raw": 0, "pending": 0, "through": 0, "beats": 0, "overlap": 0,
             "kept": 0}
    layer_modes = {}

    await b.reset_and_prime()

    for layer in range(_env_int("LAYERS", 12)):
        # formats of the layer: the build's, or (runtime formats) any the build can read
        if runtime:
            b.lisp, b.lwsp = rng.randint(0, isp), rng.randint(0, wsp)
        layer_modes[(b.lisp, b.lwsp)] = layer_modes.get((b.lisp, b.lwsp), 0) + 1
        # sparse activations: at most 15 positions (16 overflow the 4-bit address SPad, bug #53)
        limit = 15 if b.lisp and not banks else 16
        b.overlap = int(banks and rng.random() < 0.75)
        stats["overlap"] += b.overlap
        while True:
            c0, amax = rng.randint(1, 5), rng.randint(1, 4)
            if c0 * amax <= limit:
                break
        m0 = rng.randint(1, 16)
        raw = int(b.lwsp and rng.random() < 0.25)
        xrep = rng.randint(0, 3)
        # configuration stream: [26:18] = amax | xrep << 4 | raw << 8, [17:9] = C0 | dense activations << 8,
        # [8:0] = M0 | dense weights << 8 (the two dense bits: runtime formats only) | overlapped passes << 7
        iact_dense, wght_dense = int(isp and not b.lisp), int(wsp and not b.lwsp)
        for word in (amax | (xrep << 4) | (raw << 8), c0 | (iact_dense << 8),
                     m0 | (wght_dense << 8) | (b.overlap << 7)):
            await b.step(enable_stream_i=1, data_stream_i=word)
        await b.step()
        stats["layers"] += 1
        stats["raw"] += raw
        npasses = rng.randint(1, 4)
        once = banks >= 2 and rng.random() < 0.3          # weights for the first pass only
        cur = b.make_pass(m0, c0, amax, raw)
        if _env_int("DEBUG_LAYERS", 0):
            dut._log.info("layer %d (%d, %d): M0 %d C0 %d amax %d raw %d xrep %d, first pass %d: tokens %s, %d weight "
                          "words", layer, b.lisp, b.lwsp, m0, c0, amax, raw, xrep, b.pass_idx + 1, cur["info"]["cols"],
                          len(cur["wstream"]))
        await b.load(cur)
        pending_compute = False
        for k in range(npasses):
            b.pass_idx += 1
            if rng.random() < 0.15 and not pending_compute:
                # an idle PE passes psums through
                await b.readout(rng.randint(1, 6), None, [])
                await b.wait_state((0,))
                stats["through"] += 1
            nxt = b.make_pass(m0, c0, amax, raw, reuse=cur if once else None) if k + 1 < npasses else None
            stats["kept"] += int(once and nxt is not None)
            if not pending_compute:
                await b.step(compute_i=1)
            if b.overlap and nxt is not None:
                b.queue_iacts(nxt, rng.choice([2, 2, 3, 4, 7, 12, 25]))
                if banks >= 2:
                    b.queue_wghts(nxt, rng.choice([2, 2, 3, 4, 7, 12, 25]))
            if not await b.wait_state((7, 9), limit=1500):
                break
            stats["empty"] += int(b.state() == 9)
            enter = b.cycle
            if b.overlap and nxt is not None and banks < 2:
                for _ in range(40):
                    if int(dut.wght_ready.value):
                        break
                    await b.step()
                await b.load(nxt, "w")
            elif nxt is not None and not b.overlap:
                for _ in range(40):
                    if int(dut.iact_ready.value) and int(dut.wght_ready.value):
                        break
                    await b.step()
                await b.load(nxt)
            while b.cycle < enter + rng.randint(5, 15):
                await b.step()
            compute_at = None
            if nxt is not None and not b.overlap and rng.random() < 0.3:
                compute_at = rng.randint(0, max(0, m0 - 1))
                stats["pending"] += 1
            await b.readout(max(1, m0), compute_at, cur["model"])
            pending_compute = compute_at is not None
            if not pending_compute:
                await b.wait_state((0,))
            while b.iact_queue or b.wght_queue:
                await b.step()
            if banks >= 2:
                # the next compute pulse comes at the earliest one cycle after the PE became idle and three cycles
                # after the last word
                while b.quiet < 2:
                    await b.step()
                for _ in range(rng.choice([0, 0, 1, 3])):
                    await b.step()
            else:
                for _ in range(rng.randint(2 * b.overlap, 3)):
                    await b.step()
            b.check_pass(b.pass_idx, b.timing.get(b.pass_idx, {}), cur["info"], cur["empty"])
            stats["passes"] += 1
            stats["beats"] += b.timing.get(b.pass_idx, {}).get("beats", 0)
            cur = nxt
        if len(b.errors) >= 25:
            break
    for _ in range(10):
        await b.step()
    dut._log.info("seed %d (iact %s, weights %s): %d layers (%d raw), %d passes (%d empty, %d with compute during "
                  "read-out, %d pass-through read-outs), %d beats, %d read-out words checked against the model, "
                  "%d cycles; layers per (iact, weight) format %s", seed, "sparse" if isp else "dense",
                  "CSC" if wsp else "dense", stats["layers"], stats["raw"], stats["passes"], stats["empty"],
                  stats["pending"], stats["through"], stats["beats"], b.checked, b.cycle,
                  {k: layer_modes[k] for k in sorted(layer_modes)} if runtime else "fixed")
    if banks:
        dut._log.info("%d layers with overlapped passes, %d activation and %d weight words arrived while the PE "
                      "computed, %d passes with kept weights", stats["overlap"], b.during, b.wght_during, stats["kept"])
        assert stats["overlap"] and b.during > 50, "the test never loaded activations during a computing pass"
        assert banks < 2 or b.wght_during > 20, "the test never loaded weights during a computing pass"
    assert not b.errors, "\n".join(b.errors[:25])
