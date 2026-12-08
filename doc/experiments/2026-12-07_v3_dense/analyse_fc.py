# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""analyse_fc.py <fc_trace.jsonl> ...: judge a converter RAM trace of probe_fc.py with the criteria proposed for the
rewritten FC activation check (bug #5), and say what the old live checker would have reported.

Expected layout (that of rtl_test_utils.check_fc_activation_writes, written as a map, with the address stride the RTL
uses): for K tile t, PE pair p, virtual PE row v, bank = v % NUM_GLB_IACT, address = t * (channels/2) * S + p * S +
v // NUM_GLB_IACT with S = ceil(PE_rows / NUM_GLB_IACT) (one address counter for all banks; the old checker used the
row count of each bank, wrong when PE_rows is not a multiple of the bank count, --old-layout), the pair input[s],
input[s+1] with s = (t * CLUSTER_ROWS + cluster row) * PE_rows * channels + p * PE_rows * 2 + v * 2 (0 past the end of
the input); every cluster column holds the same vector.

New criteria:
  R1 every read of an address of the layout returns the expected pair (what the PEs consume);
  R2 every address of the layout is read at least once (no activation skipped);
  R3 the RAM image (last write per address) at the first read equals the layout (what the old check meant);
  info: writes per address (the RTL writes all banks every cycle while it fills them one by one), reads outside the
        layout (prefetch past the end; X in simulation)."""
import collections
import json
import sys


def expected_map(h, old_layout=False):
    """Address -> expected pair. The RTL drives one address counter for all banks: every pair takes
    ceil(PE_rows / banks) addresses in every bank, and a bank with fewer PE rows keeps a copy in its spare slot (not
    checked). The old checker gave every bank its own row count (rows_in_bank), which equals the shared stride only
    when PE_rows is a multiple of the bank count (old_layout=True reproduces it)."""
    banks, pe_rows, rows, cols, ch = h["banks"], h["pe_rows"], h["rows"], h["cols"], h["channels"]
    act, mask = h["activations"], (1 << h["iact_bits"]) - 1
    stride = -(-pe_rows // banks)
    exp = {}
    # K tiles: needed_wght_transmissions counts every (K tile, psum pass); the RAM holds each K tile once and every
    # psum pass reads it again (diff_iact_layer = needed_wght_transmissions / needed_psum_transmissions)
    tiles = h["wght_transmissions"] // (h.get("psum_transmissions") or 1)
    for tile in range(tiles):
        for row in range(rows):
            for pair in range(ch // 2):
                for v in range(pe_rows):
                    bank = v % banks
                    rows_in_bank = (pe_rows + banks - 1 - bank) // banks if old_layout else stride
                    addr = tile * (ch // 2) * rows_in_bank + pair * rows_in_bank + v // banks
                    s = (tile * rows + row) * pe_rows * ch + pair * pe_rows * 2 + v * 2
                    val = [act[i] & mask if i < len(act) else 0 for i in (s, s + 1)]
                    for col in range(cols):
                        exp[(col, row, bank, addr)] = val
    return exp


def analyse(path, old_layout=False):
    lines = open(path).read().splitlines()
    h = json.loads(lines[0])
    exp = expected_map(h, old_layout)
    image, writes = {}, collections.Counter()
    first_read_image = None
    bad_reads, reads_in, reads_out, read_keys = [], 0, collections.Counter(), set()
    states_w = collections.Counter()
    for line in lines[1:]:
        kind, cycle, state, col, row, bank, addr, v0, v1 = json.loads(line)
        key = (col, row, bank, addr)
        if kind == "W":
            image[key] = [v0, v1]
            writes[key] += 1
            states_w[state] += 1
            continue
        if first_read_image is None:
            first_read_image = dict(image)
        if key in exp:
            reads_in += 1
            read_keys.add(key)
            if [v0, v1] != exp[key]:
                bad_reads.append((cycle, key, [v0, v1], exp[key]))
        else:
            reads_out[(v0 is None)] += 1
    first_read_image = first_read_image if first_read_image is not None else image
    unread = sorted(set(exp) - read_keys)
    image_bad = [(k, first_read_image.get(k), v) for k, v in sorted(exp.items()) if first_read_image.get(k) != v]
    per_addr = collections.Counter(writes[k] for k in exp)
    print(f"{path}")
    print(f"  layout {len(exp)} addresses (banks {h['banks']}, PE rows {h['pe_rows']}, cluster rows {h['rows']}, "
          f"columns {h['cols']}, channels/PE {h['channels']}, K tiles "
          f"{h['wght_transmissions'] // (h.get('psum_transmissions') or 1)}, psum passes "
          f"{h.get('psum_transmissions') or 1})")
    print(f"  writes {sum(writes.values())} (by main FSM state {dict(states_w)}), per layout address {dict(per_addr)}, "
          f"outside the layout (spare slots) {sum(v for k, v in writes.items() if k not in exp)}")
    print(f"  R1 reads in layout {reads_in}, wrong {len(bad_reads)}" + (f": first {bad_reads[:3]}" if bad_reads else ""))
    print(f"  R2 layout addresses never read {len(unread)}" + (f": {unread[:6]}" if unread else ""))
    print(f"  R3 image at first read wrong {len(image_bad)}" + (f": {image_bad[:3]}" if image_bad else ""))
    print(f"  reads outside the layout {sum(reads_out.values())} (X data: {reads_out[True]})")
    old = "would PASS" if all(n == 1 for n in per_addr) and not image_bad else "FAILS (more than one write per address)"
    print(f"  old live checker: {old}")
    return not bad_reads and not unread and not image_bad


if __name__ == "__main__":
    old = "--old-layout" in sys.argv
    ok = all([analyse(p, old) for p in sys.argv[1:] if not p.startswith("--")])
    print("ALL OK" if ok else "SOME WRONG")
