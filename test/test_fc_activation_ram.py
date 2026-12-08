# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Read-side check of the converter RAMs of a Dense layer (bug #5, rewritten 2026-12-07: D1 of
doc/experiments/2026-12-07_v3_dense.md): rtl_test_utils.fc_activation_layout and FcActivationRamCheck, without a
simulator. The layout against the formula of the live checker it replaces (equal when the PE rows are a multiple of
the banks), the shared address stride otherwise, synthetic traces written the way the converter writes (every bank
every cycle, only the last write right) with mutations, and two converter RAM traces recorded from the RTL
(test/data/fc_ram/, doc/experiments/2026-12-07_v3_dense/probe_node.py).

Usage (from the repository root):  venv/bin/python -m pytest -q test/test_fc_activation_ram.py
"""
import json
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
from open_eye import rtl_test_utils as rtl  # noqa: E402

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "fc_ram")


def old_layout(banks, pe_rows, rows, cols, channels, tiles, activations, iact_bits):
    """The map of the live checker before 2026-12-07: every bank its own row count (positions past the input as None,
    the new map's "don't care"; the old checker wanted 0 there)."""
    mask = (1 << iact_bits) - 1
    layout = {}
    for tile in range(tiles):
        for row in range(rows):
            for pair in range(channels // 2):
                for virtual_row in range(pe_rows):
                    bank = virtual_row % banks
                    rows_in_bank = (pe_rows + banks - 1 - bank) // banks
                    address = tile * (channels // 2) * rows_in_bank + pair * rows_in_bank + virtual_row // banks
                    source = (tile * rows + row) * pe_rows * channels + pair * pe_rows * 2 + virtual_row * 2
                    values = [int(activations[i]) & mask if i < len(activations) else None
                              for i in (source, source + 1)]
                    for column in range(cols):
                        layout[(column, row, bank, address)] = values
    return layout


def ramp(n):
    return [(3 * i + 1) % 200 - 60 for i in range(n)]


@pytest.mark.parametrize("banks,pe_rows", [(1, 1), (1, 3), (2, 4), (3, 3), (4, 4), (3, 6), (2, 2)])
@pytest.mark.parametrize("rows,cols,channels,tiles", [(1, 1, 2, 1), (2, 2, 12, 1), (2, 1, 6, 3), (4, 2, 4, 2)])
def test_layout_equals_old_formula_when_rows_divide(banks, pe_rows, rows, cols, channels, tiles):
    k = rows * pe_rows * channels * tiles - 5          # the last pairs past the input: don't care
    args = (banks, pe_rows, rows, cols, channels, tiles, ramp(k), 8)
    assert rtl.fc_activation_layout(*args) == old_layout(*args)


def test_layout_shared_stride():
    """3 PE rows on 2 banks: stride 2 in both banks; bank 1 holds PE row 1 at addresses 0, 2, 4, ... and its spare slots
    (1, 3, 5, ...) are not in the layout (the old map put PE row 1 of pair 1 at bank 1 address 1)."""
    act = list(range(1, 25))                            # K 24, 1 cluster row, 12 channels per PE row: 1 tile
    layout = rtl.fc_activation_layout(2, 3, 1, 1, 12, 1, act, 8)
    bank0 = sorted(a for (_, _, b, a) in layout if b == 0)
    bank1 = sorted(a for (_, _, b, a) in layout if b == 1)
    assert bank0 == list(range(12))                     # PE rows 0 and 2: addresses 2p, 2p + 1
    assert bank1 == list(range(0, 12, 2))               # PE row 1: address 2p only
    assert layout[(0, 0, 1, 2)] == [act[1 * 6 + 2], act[1 * 6 + 3]]     # pair 1, PE row 1: input 8, 9 (s = 6 + 2)
    assert layout[(0, 0, 0, 3)] == [act[6 + 4], act[6 + 5]]             # pair 1, PE row 2
    assert old_layout(2, 3, 1, 1, 12, 1, act, 8)[(0, 0, 1, 1)] == [act[8], act[9]]


def test_layout_values():
    layout = rtl.fc_activation_layout(1, 3, 2, 2, 2, 1, [-1, 127, -128, 5], 8)
    assert layout[(0, 0, 0, 0)] == [255, 127]          # masked to IACT_Bitwidth
    assert layout[(1, 0, 0, 0)] == [255, 127]          # every cluster column holds the same vector
    assert layout[(0, 0, 0, 1)] == [128, 5]
    assert layout[(0, 1, 0, 2)] == [None, None]        # past the end of the input: don't care
    assert len(layout) == 2 * 2 * 3


def test_layout_half_padded_pair():
    layout = rtl.fc_activation_layout(1, 3, 1, 1, 2, 1, [7, 8, 9], 8)
    assert layout[(0, 0, 0, 1)] == [9, None]
    assert layout[(0, 0, 0, 2)] == [None, None]


def converter_trace(layout, banks, stale=0):
    """The converter's way: for every address one cycle per bank in which ALL banks are written; only the bank being
    filled gets its value (0 for a position past the input), the others a stale one (overwritten when their own cycle
    comes); then every address read, plus one prefetch past the end (X)."""
    layout = {key: [0 if v is None else v for v in value] for key, value in layout.items()}
    events = []
    by_address = {}
    for (column, row, bank, address), values in layout.items():
        by_address.setdefault((column, row, address), {})[bank] = values
    for (column, row, address), per_bank in sorted(by_address.items()):
        for filling in sorted(per_bank):
            for bank in range(banks):
                if bank == filling:
                    values = per_bank[filling]
                else:
                    values = per_bank.get(bank, [stale, stale]) if bank < filling else [stale, stale]
                events.append(("W", (column, row, bank, address), list(values)))
    for (column, row, address), per_bank in sorted(by_address.items()):
        for bank in per_bank:
            events.append(("R", (column, row, bank, address), list(per_bank[bank])))
    events.append(("R", (0, 0, 0, max(a for (_, _, _, a) in layout) + 1), [None, None]))
    return events


def run(layout, events):
    check = rtl.FcActivationRamCheck(layout)
    for kind, key, values in events:
        (check.write if kind == "W" else check.read)(key, values)
    return check


@pytest.fixture
def layout3():
    return rtl.fc_activation_layout(3, 3, 2, 2, 6, 2, ramp(2 * 2 * 3 * 6), 8)


def test_converter_trace_passes(layout3):
    check = run(layout3, converter_trace(layout3, 3, stale=77))
    assert check.errors() == []
    assert max(check.writes.values()) == 3              # an address is written once per bank: not an error
    assert check.reads_out == 1 and check.reads_out_x == 1
    assert "per layout address {3: 72}" in check.summary()


def test_wrong_intermediate_write_passes(layout3):
    events = converter_trace(layout3, 3)
    index = next(i for i, (k, key, _) in enumerate(events) if k == "W" and key[2] == 2)   # bank 2, filled later
    events[index] = ("W", events[index][1], [11, 22])
    assert run(layout3, events).errors() == []


def test_wrong_last_write_fails(layout3):
    events = converter_trace(layout3, 3)
    key = sorted(layout3)[5]
    last = max(i for i, (k, kk, _) in enumerate(events) if k == "W" and kk == key)
    events[last] = ("W", key, [layout3[key][0] ^ 1, layout3[key][1]])
    reads = [i for i, (k, kk, _) in enumerate(events) if k == "R" and kk == key]
    events[reads[0]] = ("R", key, [layout3[key][0] ^ 1, layout3[key][1]])     # the RAM returns what was written
    errors = run(layout3, events).errors()
    assert [e[:3] for e in errors] == ["R1:", "R3:"]


def test_wrong_read_fails(layout3):
    events = converter_trace(layout3, 3)
    i = next(i for i, (k, _, _) in enumerate(events) if k == "R")
    events[i] = ("R", events[i][1], [None, None])                              # X from a layout address
    assert [e[:3] for e in run(layout3, events).errors()] == ["R1:"]


def test_skipped_read_fails(layout3):
    events = converter_trace(layout3, 3)
    key = sorted(layout3)[-1]
    events = [e for e in events if not (e[0] == "R" and e[1] == key)]
    errors = run(layout3, events).errors()
    assert [e[:3] for e in errors] == ["R2:"] and str(key) in errors[0]


def test_write_after_first_read_fails(layout3):
    """An activation that arrives only after the computation started: R3 (the image at the first read)."""
    events = converter_trace(layout3, 3)
    key = sorted(layout3)[-1]
    writes = [e for e in events if e[0] == "W" and e[1] == key]
    events = [e for e in events if not (e[0] == "W" and e[1] == key)]
    first_read = next(i for i, e in enumerate(events) if e[0] == "R")
    events[first_read + 1:first_read + 1] = writes
    assert [e[:3] for e in run(layout3, events).errors()] == ["R3:"]


@pytest.fixture
def layout_pad():
    """K 21 on 2 cluster rows x 3 PE rows x 6 channels (18 per row): row 1 holds the pair 18, 19, the half pair 20, -
    and 7 padding addresses (pairs starting at 22, 24, ..., 34)."""
    return rtl.fc_activation_layout(3, 3, 2, 1, 6, 1, ramp(21), 8)


def test_padding_unwritten_or_x_passes(layout_pad):
    """What the RTL does past the input (test_dense_chain[mlp_cr4], test_dense_input[k6001_cr2]): addresses holding
    only padding never written, or written and read as X; the second slot of the last pair garbage."""
    padding = {k for k, v in layout_pad.items() if v == [None, None]}
    assert len(padding) == 7
    events = [e for e in converter_trace(layout_pad, 3) if e[1] not in padding]
    events += [("R", key, [None, None]) for key in sorted(padding)][:3]               # some read, as X
    half = next(k for k, v in layout_pad.items() if v[0] is not None and v[1] is None)
    assert layout_pad[half] == [ramp(21)[20] & 255, None]
    events = [(k, key, [v[0], 99] if key == half else v) for k, key, v in events]
    check = run(layout_pad, events)
    assert check.errors() == []
    assert check.reads_pad == 3 and check.reads_pad_x == 3
    assert "(+ 7 padding)" in check.summary() and "of padding 3 (X 3)" in check.summary()


def test_padding_does_not_hide_activations(layout_pad):
    half = next(k for k, v in layout_pad.items() if v[0] is not None and v[1] is None)
    events = converter_trace(layout_pad, 3)
    events = [(k, key, [v[0] ^ 1, v[1]] if key == half and k == "R" else v) for k, key, v in events]
    assert [e[:3] for e in run(layout_pad, events).errors()] == ["R1:"]                # the real slot is checked
    events = [e for e in converter_trace(layout_pad, 3) if not (e[0] == "R" and e[1] == half)]
    assert [e[:3] for e in run(layout_pad, events).errors()] == ["R2:"]                # and must be read


def test_no_reads_fails(layout3):
    events = [e for e in converter_trace(layout3, 3) if e[0] == "W"]
    errors = run(layout3, events).errors()
    assert [e[:3] for e in errors] == ["R2:"]


def replay(name):
    with open(os.path.join(DATA, name)) as f:
        lines = f.read().splitlines()
    h = json.loads(lines[0])
    tiles = h["wght_transmissions"] // (h.get("psum_transmissions") or 1)
    layout = rtl.fc_activation_layout(h["banks"], h["pe_rows"], h["rows"], h["cols"], h["channels"], tiles,
                                      h["activations"], h["iact_bits"])
    events = []
    for line in lines[1:]:
        kind, _cycle, _state, column, row, bank, address, v0, v1 = json.loads(line)
        events.append((kind, (column, row, bank, address), [v0, v1]))
    return h, layout, events


@pytest.mark.parametrize("name", ["ktiles_i2.jsonl", "k64_n40_iact3.jsonl"])
def test_rtl_trace_passes(name):
    """Recorded from the RTL: test_dense_unequal_k_tiles[2] (3 PE rows on 2 banks, 2 K tiles: the shared stride) and
    test_dense_readout[k64_n40_iact3] (3 banks, 2 psum passes: each K tile read once per pass). The live checker
    before 2026-12-07 failed both (writes per address, layout, tiles counted per psum pass)."""
    h, layout, events = replay(name)
    check = run(layout, events)
    assert check.errors() == []
    assert check.reads_in >= len(layout) * (h.get("psum_transmissions") or 1)


@pytest.mark.parametrize("name", ["ktiles_i2.jsonl", "k64_n40_iact3.jsonl"])
def test_rtl_trace_mutated_fails(name):
    h, layout, events = replay(name)
    i = next(i for i, (k, key, _) in enumerate(events) if k == "R" and key in layout)
    key, values = events[i][1], events[i][2]
    events[i] = ("R", key, [values[0] ^ 4, values[1]])
    assert [e[:3] for e in run(layout, events).errors()] == ["R1:"]
    _, layout, events = replay(name)
    events = [e for e in events if not (e[0] == "R" and e[1] == key)]
    assert [e[:3] for e in run(layout, events).errors()] == ["R2:"]


@pytest.mark.parametrize("sim,env,name,expected", [
    ("Icarus Verilog", {}, "Dense", True),                                   # the default
    ("Icarus Verilog", {}, "Convolution2D", False),
    ("Icarus Verilog", {}, "Pooling", False),
    ("Verilator", {}, "Dense", False),                                       # internal RAMs not public
    ("Verilator", {"OPENEYE_CHECK_FC_WRITES": "1"}, "Dense", True),
    ("Icarus Verilog", {"OPENEYE_CHECK_FC_WRITES": "0"}, "Dense", False),
    ("Icarus Verilog", {"OPENEYE_SKIP_FC_WRITE_CHECK": "1"}, "Dense", False),
    ("Icarus Verilog", {"OPENEYE_CHECK_FC_WRITES": "1", "OPENEYE_SKIP_FC_WRITE_CHECK": "1"}, "Dense", False),
])
def test_check_enabled(sim, env, name, expected, monkeypatch):
    monkeypatch.setattr(rtl.cocotb, "SIM_NAME", sim, raising=False)
    monkeypatch.delenv("OPENEYE_CHECK_FC_WRITES", raising=False)
    monkeypatch.delenv("OPENEYE_SKIP_FC_WRITE_CHECK", raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    assert rtl.fc_activation_ram_check_enabled(types.SimpleNamespace(layer_name=name)) is expected
