# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Side-by-side test of PE.v and pe_b (step S2.4, doc/experiments/2026-12-01_s2_4_pe_b.md), bench tb_pe_equiv.v.

Both PEs get the same inputs, driven as a cluster drives a PE:
  * a layer: the configuration stream (3 words: M0, C0, iact addr max, x line repetitions, raw weights), then passes;
  * a pass's data: activations (C0 x addr max positions, a share zero; a word of two slots held two cycles, one
    activation per word and cycle when C0 = 1) and weights (CSC from the project's encoder conv_wght_encoding,
    sometimes with FILLER words after the block; raw / FC passes with the dense layout and the raw bit; dense PE:
    two 8-bit weights per word), one word per cycle, iacts or weights first, random gaps;
  * compute_i; the next pass's data is loaded while the PE waits (WAIT_TO_SEND_PSUM, or an empty pass once its
    ready signals are up); the read-out (psum_enable_i for M0 cycles, random psum_data_i) starts 5 to 15 cycles
    after the PE reaches WAIT (PE.v: 5 or more, doc/experiments/2026-11-30_pe_b_interface.md 11.5); sometimes the next
    compute_i comes during the read-out (compute_pending), sometimes an idle PE passes psums through.
Compared in every cycle: iact_ready_o, wght_ready_o, psum_ready_o, psum_enable_o; psum_data_o when psum_enable_o is
high. The first mismatches are reported with the cycle, the pass and both state codes.
Every read-out word is also checked against a Python model of the psums (both PEs). Per pass (values_valid of each
PE): same first-beat cycle; pe_b has exactly the words of its columns and no more idle cycles than the S2.3 model; when
pe_b reaches WAIT d cycles earlier, d equals the difference of (beats + idle cycles), and ready / psum_ready
mismatches are allowed only between the two WAIT entries (+3). All SPads are primed once (PE.v reads past the pass).
A pass where PE.v is wrong or hangs (bugs #54-#56) is reported as a PE.v finding; pe_b is then checked against the
model alone, and after a hang both PEs are reset and primed again.
Environment: SEED, LAYERS; diagnostics: DEBUG_LAYERS=1 (layer configurations), DEBUG_PASS=<n> (sparse FSM trace).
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


def _env_int(name, default):
    return int(os.environ.get(name, default))


def _u8(v):
    return v & 0xFF


class Bench:
    def __init__(self, dut, sparse, rng):
        self.dut, self.sparse, self.rng = dut, sparse, rng
        self.cycle, self.errors, self.pass_idx = 0, [], -1
        self.compared = {"cycles": 0, "words": 0}
        self.mismatches = []                      # (cycle, pass, signal, old, new)
        self.expect = {}                          # cycle -> expected psum_data_o (Python model)
        self.lockstep = True                      # False while PE.v hangs: pe_b is checked against the model only
        self.golden_checked = 0
        self.hangs = []
        self.old_wrong = {}                       # pass -> read-out words where PE.v differs from the model
        self.pass_cfg = {}
        self.timing = {}                          # pass -> {"old": WAIT entry, "new": WAIT entry, "info": pass data}
        self.last_states = (0, 0)

    async def step(self, **inputs):
        dut = self.dut
        await FallingEdge(dut.clk_i)
        for name in INPUTS:
            getattr(dut, name).value = inputs.get(name, 1 if name == "psum_ready_i" else 0)
        await Timer(1, unit="ns")
        so, sn = self.state("old"), self.state("new")
        for which, st, last in (("old", so, self.last_states[0]), ("new", sn, self.last_states[1])):
            if st == 7 and last != 7:
                self.timing.setdefault(self.pass_idx, {})[which] = self.cycle
        self.last_states = (so, sn)
        for which in ("old", "new"):
            if int(getattr(dut, f"{which}_pe").values_valid.value):
                t = self.timing.setdefault(self.pass_idx, {})
                t[f"{which}_beats"] = t.get(f"{which}_beats", 0) + 1
                t.setdefault(f"{which}_first", self.cycle)
                t[f"{which}_last"] = self.cycle
        if self.pass_idx == _env_int("DEBUG_PASS", -1) and so not in (0, 8) and self.sparse:   # sparse FSM internals
            op = dut.old_pe
            fsm = op.gen_sparse_fsm
            dut._log.info("c%d old st %d vv %s waddr %s wdata %s iact %s end %s words %s | new st %d vv %s", self.cycle,
                          so, op.values_valid.value, op.wght_data_SPad_addr.value, op.wght_data_SPad_data_r.value,
                          op.iact_data_current_3.value, fsm.wght_data_end.value,
                          op.second_spad_words_wght.value, sn, dut.new_pe.values_valid.value)
            dut._log.info("c%d   cur %s count %s N %s iaddr %s idata_addr %s next %s", self.cycle,
                          fsm.iact_addr_current.value, fsm.iact_addr_count.value, op.iact_addr_SPad_data_r.value,
                          op.iact_addr_SPad_addr.value, op.iact_data_SPad_addr.value, fsm.next_iact.value)
        for sig in ("iact_ready", "wght_ready", "psum_ready", "psum_enable"):
            o, n = int(getattr(dut, f"old_{sig}").value), int(getattr(dut, f"new_{sig}").value)
            if o != n:
                self.mismatches.append((self.cycle, self.pass_idx, sig, o, n, so, sn))
        new_right = None
        if self.cycle in self.expect:
            want = self.expect.pop(self.cycle)
            for which in (("old", "new") if self.lockstep else ("new",)):
                en, data = int(getattr(dut, f"{which}_psum_enable").value), getattr(dut, f"{which}_psum_data").value
                right = bool(en) and data.is_resolvable and int(data) == want
                if which == "new":
                    new_right = right
                    if not right:
                        self.errors.append(f"cycle {self.cycle} pass {self.pass_idx}: pe_b psum_data {data} (enable "
                                           f"{en}), model {want}")
                elif not right:
                    self.old_wrong.setdefault(self.pass_idx, 0)       # PE.v wrong, pe_b checked on its own
                    self.old_wrong[self.pass_idx] += 1
            self.golden_checked += 1
        if not self.lockstep:
            self.cycle += 1
            return
        if int(dut.old_psum_enable.value) and int(dut.new_psum_enable.value):
            o, n = dut.old_psum_data.value, dut.new_psum_data.value
            if (not n.is_resolvable or not o.is_resolvable or int(o) != int(n)) and not new_right:
                self.mismatches.append((self.cycle, self.pass_idx, "psum_data", str(o), str(n), so, sn))
            self.compared["words"] += 1
        self.compared["cycles"] += 1
        self.cycle += 1

    async def reset_and_prime(self, reset=True):
        """Optionally reset both PEs, then prime every SPad entry (16 activations, 16 weight columns, 192 weight
        words) with one load that is never computed: PE.v reads ahead past the last activation of a pass (the next
        entry and its column pointers); an entry never written is X in simulation and hangs its FSM, where hardware
        would read an old value."""
        if reset:
            self.dut.rst_ni.value = 0
            for _ in range(3):
                await self.step()
            self.dut.rst_ni.value = 1
            self.last_states = (0, 0)
        for word in (4, 4, 24):                          # amax 4, C0 4, M0 24
            await self.step(enable_stream_i=1, data_stream_i=word)
        await self.step()
        await self.load(self.make_pass(24, 4, 4, 0, nonzero=True))
        for _ in range(4):
            await self.step()

    def state(self, which):
        return int(getattr(self.dut, f"{which}_pe").current_state_computing.value)

    def classify(self):
        """Split the mismatches into those explained by a pass that pe_b finished earlier (fewer idle cycles: its
        ready / psum_ready signals rise earlier, between its WAIT entry and PE.v's WAIT entry + 3) and the rest."""
        unexplained = []
        hung = {h["pass"] for h in self.hangs}
        for c, p, sig, o, n, so, sn in self.mismatches:
            if p in hung:                                # PE.v stuck (bug #54): pe_b was checked against the model
                continue
            t = self.timing.get(p, {})
            faster = "old" in t and "new" in t and t["new"] < t["old"]
            if sig in ("iact_ready", "wght_ready", "psum_ready") and faster and t["new"] - 1 <= c <= t["old"] + 3:
                continue
            unexplained.append(f"cycle {c} pass {p}: {sig} old {o} new {n} (states old {so} new {sn})")
        return unexplained

    # ----------------------------------------------------------------------------------------------------------
    def make_pass(self, m0, c0, amax, raw, nonzero=False):
        rng = self.rng
        positions = c0 * amax
        zero_p = 0.0 if nonzero else rng.choice([0.0, 0.0, 0.3, 0.6, 1.0])
        iacts = [0 if rng.random() < zero_p else rng.choice([v for v in range(-128, 128) if v != 0])
                 for _ in range(positions)]
        wzero = 0.0 if nonzero else (rng.choice([0.0, 0.3, 0.6]) if self.sparse and not raw else rng.choice([0.0, 0.3]))
        while True:
            columns = [[0 if rng.random() < wzero else rng.randint(-128, 127) for _ in range(m0)]
                       for _ in range(positions)]
            if not self.sparse or raw:
                block = positions * math.ceil(m0 / 2)
                words = cwe.encode_dense(columns, 2, block, block) if self.sparse else \
                    [[[c[2 * k + p] if 2 * k + p < m0 else 0, 0] for p in range(2)]
                     for c in columns for k in range(math.ceil(m0 / 2))]
                break
            block = positions * math.ceil(m0 / 2) + rng.choice([0, 0, 1, 2])
            try:
                words = cwe.encode_columns(columns, 2, block, block)
                break
            except ValueError:
                continue
        lane = 12 if self.sparse else 8
        wstream = [sum((_u8(v) | ((oh << 8) if self.sparse else 0)) << (lane * p) for p, (v, oh) in enumerate(w))
                   for w in words]
        slot = 12 if self.sparse else 8
        per_word = 1 if c0 == 1 else 2
        padded = iacts + [0] * (-len(iacts) % per_word)
        istream = [(sum(_u8(padded[i + k]) << (k * slot) for k in range(per_word)), per_word)
                   for i in range(0, len(padded), per_word)]
        # the pass's tokens and the word count of their columns; PE.v loses a cycle after every 1-word column that
        # is not the last (S2.0), pe_b none when every column follows the one before (S2.3)
        toks = [i for i, v in enumerate(iacts) if v != 0 or not self.sparse]
        if self.sparse and not raw:
            lengths = [math.ceil(len(cwe.column_entries(c)) / 2) for c in columns]
        else:
            lengths = [math.ceil(m0 / 2)] * positions
        # pe_b (S2.3): beats = the words of the tokens' columns; an idle cycle after a 1-word column when the next
        # column does not follow it (two address SPad reads)
        new_idle = 0
        for a, b in zip(toks, toks[1:]):
            if self.sparse and lengths[a] == 1 and b != a + 1 and b != 0:
                new_idle += 1
        info = {"cols": [(t, lengths[t]) for t in toks], "new_beats": sum(lengths[t] for t in toks),
                "new_idle": new_idle}
        model = [sum(iacts[c] * columns[c][f] for c in range(positions)) for f in range(m0)]
        return {"istream": istream, "wstream": wstream, "empty": self.sparse and not any(iacts), "info": info,
                "model": model}

    async def load(self, p):
        rng = self.rng
        parts = [("i", p["istream"]), ("w", p["wstream"])]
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
            if self.state("old") in states:
                return True
            await self.step()
        self.errors.append(f"pass {self.pass_idx}: old PE never reached state {states}")
        return False

    async def readout(self, n, compute_at=None, model=None):
        for k in range(n):
            psum_in = self.rng.randint(0, (1 << 20) - 1)
            add = model[k] if model is not None and k < len(model) else 0
            self.expect[self.cycle + 3] = (psum_in + add) & ((1 << 20) - 1)
            await self.step(psum_enable_i=1, psum_data_i=psum_in, compute_i=int(compute_at == k))
        await self.step()


@cocotb.test()
async def test_equiv(dut):
    sparse = int(dut.SPARSITY_EN.value) == 1
    seed = _env_int("SEED", 1)
    rng = random.Random(seed)
    b = Bench(dut, sparse, rng)
    cocotb.start_soon(Clock(dut.clk_i, 10, unit="ns").start())
    for name in INPUTS:
        getattr(dut, name).value = 0
    dut.rst_ni.value = 0
    for _ in range(3):
        await RisingEdge(dut.clk_i)
    dut.rst_ni.value = 1
    stats = {"layers": 0, "passes": 0, "empty": 0, "raw": 0, "pending": 0, "through": 0, "hangs": 0}

    await b.reset_and_prime(reset=False)

    for layer in range(_env_int("LAYERS", 12)):
        limit = 15 if sparse else 16
        while True:
            c0, amax = rng.randint(1, 5), rng.randint(1, 4)
            if c0 * amax <= limit:
                break
        m0 = rng.randint(1, 16)
        raw = int(sparse and rng.random() < 0.25)
        xrep = rng.randint(0, 3)
        # configuration stream: [26:18] = amax | xrep << 4 | raw << 8, [17:9] = C0, [8:0] = M0
        for word in (amax | (xrep << 4) | (raw << 8), c0, m0):
            await b.step(enable_stream_i=1, data_stream_i=word)
        await b.step()
        stats["layers"] += 1
        stats["raw"] += raw
        npasses = rng.randint(1, 4)
        cur = b.make_pass(m0, c0, amax, raw)
        if _env_int("DEBUG_LAYERS", 0):
            dut._log.info("layer %d: M0 %d C0 %d amax %d raw %d xrep %d, first pass from %d: iacts %s wstream %d words",
                          layer, m0, c0, amax, raw, xrep, b.pass_idx + 1, cur["info"]["cols"], len(cur["wstream"]))
        await b.load(cur)
        pending_compute = False
        for k in range(npasses):
            b.pass_idx += 1
            if rng.random() < 0.15 and not pending_compute:
                # an idle PE passes psums through
                await b.readout(rng.randint(1, 6), None, [])
                await b.wait_state((0,))
                stats["through"] += 1
            b.timing.setdefault(b.pass_idx, {})["info"] = cur["info"]
            b.pass_cfg[b.pass_idx] = {"M0": m0, "C0": c0, "amax": amax, "raw": raw, "cols": cur["info"]["cols"]}
            if not pending_compute:
                await b.step(compute_i=1)
            if not await b.wait_state((7, 9), limit=1500):
                # PE.v did not finish the pass (bug #54); check pe_b against the model, then reset both and go on
                b.errors.pop()                                  # wait_state's "never reached" message
                b.lockstep = False
                hang = {"pass": b.pass_idx, "M0": m0, "C0": c0, "amax": amax, "raw": raw, "cols": cur["info"]["cols"]}
                b.hangs.append(hang)
                dut._log.info("PE.v hangs in pass %d: %s", b.pass_idx, hang)
                if b.state("new") != 7:
                    b.errors.append(f"pass {b.pass_idx}: pe_b not in WAIT while PE.v hangs")
                await b.readout(max(1, m0), None, cur["model"])
                for _ in range(4):
                    await b.step()
                await b.reset_and_prime()
                b.lockstep = True
                stats["hangs"] += 1
                break
            stats["empty"] += int(b.state("old") == 9)
            enter = b.cycle
            nxt = b.make_pass(m0, c0, amax, raw) if k + 1 < npasses else None
            if nxt is not None:
                # the next pass's data: once the ready signals are up (an empty pass keeps them low for 16 cycles)
                for _ in range(40):
                    if int(dut.old_iact_ready.value) and int(dut.old_wght_ready.value):
                        break
                    await b.step()
                await b.load(nxt)
            while b.cycle < enter + rng.randint(5, 15):
                await b.step()
            compute_at = None
            if nxt is not None and rng.random() < 0.3:
                compute_at = rng.randint(0, max(0, m0 - 1))
                stats["pending"] += 1
            await b.readout(max(1, m0), compute_at, cur["model"])
            pending_compute = compute_at is not None
            if not pending_compute:
                await b.wait_state((0,))
            for _ in range(rng.randint(0, 3)):
                await b.step()
            stats["passes"] += 1
            cur = nxt
        if len(b.errors) >= 25:
            break
    for _ in range(10):
        await b.step()
    unexplained = b.classify()
    faster, extra_beats, old_idle_total = {}, 0, 0
    for p, t in sorted(b.timing.items()):
        info = t.get("info", {})
        if "new_beats" not in t and "old_beats" not in t:
            continue
        nb, ob = t.get("new_beats", 0), t.get("old_beats", 0)
        n_idle = (t["new_last"] - t["new_first"] + 1 - nb) if nb else 0
        o_idle = (t["old_last"] - t["old_first"] + 1 - ob) if ob else 0
        if info and nb != info["new_beats"]:
            b.errors.append(f"pass {p}: pe_b {nb} beats, its columns have {info['new_beats']} words")
        if info and n_idle > info["new_idle"]:
            b.errors.append(f"pass {p}: pe_b {n_idle} idle cycles, at most {info['new_idle']} expected ({info['cols']})")
        if nb and ob and t["new_first"] != t["old_first"] and p not in {h["pass"] for h in b.hangs}:
            b.errors.append(f"pass {p}: first beat {t['new_first'] - t['old_first']:+d} cycle(s) against PE.v")
        if "old" in t and "new" in t:
            d = t["old"] - t["new"]
            if d < 0:
                b.errors.append(f"pass {p}: pe_b reaches WAIT {-d} cycle(s) later than PE.v")
            elif d != (ob + o_idle) - (nb + n_idle):
                b.errors.append(f"pass {p}: pe_b {d} cycle(s) earlier, but beats + idle differ by "
                                f"{(ob + o_idle) - (nb + n_idle)} (start or end of the pass moved)")
            if d:
                faster[p] = d
                dut._log.info("pass %d: pe_b %d cycle(s) earlier: PE.v %d beats + %d idle, pe_b %d + %d; columns %s",
                              p, d, ob, o_idle, nb, n_idle, info.get("cols"))
        extra_beats += max(0, ob - nb)
        old_idle_total += o_idle
    dut._log.info("PE.v: %d extra beats (a column word read twice), %d idle cycles in passes", extra_beats,
                  old_idle_total)
    for p, n in sorted(b.old_wrong.items()):
        dut._log.info("PE.v differs from the model in %d read-out word(s) of pass %d (pe_b right): %s", n, p,
                      b.pass_cfg.get(p))
    b.errors += unexplained[:25]
    dut._log.info("%d mismatches, %d explained by faster passes, %d passes faster (%d cycles)", len(b.mismatches),
                  len(b.mismatches) - len(unexplained), len(faster), sum(faster.values()))
    dut._log.info("seed %d (%s): %d layers (%d raw), %d passes (%d empty, %d with compute during read-out, "
                  "%d pass-through read-outs), %d cycles and %d psum words compared, %d read-out words checked "
                  "against the model, PE.v hangs: %d", seed,
                  "sparse" if sparse else "dense", stats["layers"], stats["raw"], stats["passes"], stats["empty"],
                  stats["pending"], stats["through"], b.compared["cycles"], b.compared["words"], b.golden_checked,
                  stats["hangs"])
    dut._log.info("PE.v findings: %d hang(s), %d pass(es) with wrong psums", len(b.hangs), len(b.old_wrong))
    assert not b.errors, "\n".join(b.errors)
