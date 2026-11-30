"""fifo_model.py: cycle model of the P-B token path (doc/experiments/2026-11-30_pe_b_interface.md, point 3.4).

iact reader -> token FIFO (depth D) -> weight column reader -> beats. Modelled exactly as specified:
  * pass_start at cycle 0: the reader issues the iact ADDR SPad read; N (entries of the pass) is known one cycle later;
  * then the reader issues iact DATA SPad reads, one per cycle at most; a read issued in cycle c delivers its token into
    the FIFO in cycle c + 1 (synchronous SPad, 1 cycle);
  * credit rule: a read is issued only if the token will find room: occupancy + reads in flight < D. Two variants:
      "comb": the occupancy after this cycle's pop is used (tok_ready feeds the issue decision combinationally),
      "reg":  the occupancy before the pop is used (no combinational path from the weight unit to the iact SPad);
  * the weight unit holds one token and emits cfg_wpc beats for it; it accepts the next token in the cycle of the last
    beat (tok_ready = idle | (last beat & beat_ready)), so the next token's first beat follows without a gap;
  * beat_ready can be held low on random cycles (future backpressure), then the weight unit and, through the FIFO,
    the reader stall.
Checks per run: tokens leave in SPad order, none lost or duplicated, tok_last only on the final token, beats emitted =
sum over tokens of cfg_wpc, beat_last on the final beat only, FIFO never overflows; and, without backpressure, the
number of cycles with no beat between the first and the last beat (bubbles). Prints a summary table."""
import itertools
import random


def run(n, wpc, depth, variant, stall_p=0.0, seed=0):
    rng = random.Random(seed)
    fifo, inflight, rd_ptr, n_known = [], None, 0, None
    active, k = None, 0
    out_tokens, beats, beat_cycles, last_flags = [], 0, [], []
    addr_read_at = 0
    cycle = 0
    while True:
        cycle += 1
        if cycle > 10000:
            raise RuntimeError("no progress")
        # 1. SPad data arriving from last cycle's read
        if cycle == addr_read_at + 1:
            n_known = n
        if inflight is not None:
            if len(fifo) >= depth:
                raise AssertionError("FIFO overflow")
            fifo.append(inflight)
            inflight = None
        occ_before = len(fifo)
        # 2. weight unit: one beat per cycle for the active token
        beat_ready = rng.random() >= stall_p
        tok_ready = active is None
        if active is not None and beat_ready:
            beats += 1
            beat_cycles.append(cycle)
            last = active["last"] and k == wpc - 1
            last_flags.append(last)
            k += 1
            if k == wpc:
                tok_ready = True
                active = None
        if tok_ready and fifo and active is None:
            active, k = fifo.pop(0), 0
            out_tokens.append(active)
        # 3. reader issues the next SPad read under the credit rule
        occ = len(fifo) if variant == "comb" else occ_before
        if n_known is not None and rd_ptr < n_known and occ + (1 if inflight is not None else 0) < depth:
            inflight = {"addr": rd_ptr, "last": rd_ptr == n_known - 1}
            rd_ptr += 1
        if n_known is not None and rd_ptr == n_known and not fifo and inflight is None and active is None:
            break
    assert [t["addr"] for t in out_tokens] == list(range(n)), "order / loss / duplicate"
    assert [t["last"] for t in out_tokens] == [i == n - 1 for i in range(n)], "tok_last"
    assert beats == n * wpc, "beat count"
    assert last_flags == [i == beats - 1 for i in range(beats)], "beat_last"
    bubbles = (beat_cycles[-1] - beat_cycles[0] + 1 - beats) if beats else 0
    first_beat = beat_cycles[0] if beats else None
    return bubbles, first_beat


def main():
    print("| D | variant | backpressure | runs | errors | max bubbles (no backpressure) | first beat at cycle |")
    print("|---:|---|---|---:|---:|---:|---|")
    for depth, variant in itertools.product((1, 2, 3), ("comb", "reg")):
        for stall in (0.0, 0.3):
            runs = errors = 0
            worst, firsts = 0, set()
            for n in range(0, 17):
                for wpc in range(1, 9):
                    for seed in range(3 if stall else 1):
                        runs += 1
                        try:
                            b, f = run(n, wpc, depth, variant, stall, seed)
                        except (AssertionError, RuntimeError):
                            errors += 1
                            continue
                        if stall == 0:
                            worst = max(worst, b)
                            if f is not None:
                                firsts.add(f)
            print(f"| {depth} | {variant} | {'30 %' if stall else 'none'} | {runs} | {errors} | "
                  f"{worst if stall == 0 else '-'} | {sorted(firsts) if stall == 0 else '-'} |")
    # where do the bubbles come from for D = 2 "reg"?
    rows = []
    for wpc in range(1, 5):
        b, _ = run(16, wpc, 2, "reg")
        rows.append(f"cfg_wpc {wpc}: {b} bubbles over 16 tokens")
    print("\nD = 2, reg:", "; ".join(rows))


if __name__ == "__main__":
    main()
