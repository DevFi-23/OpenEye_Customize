# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Padding control of the FC activation RAM check (D1, 2026-12-07): cocotb module run through pad_node.py. The
unmodified OpenEye_FPGA_tb and check_fc_activation_ram, plus a scrambler started with the check of every Dense
layer: it writes random non-zero activations (1..255, overhead bits 0, seed PAD_SEED) into the converter RAM array
(BUFFER[bank].iact_buffer_SP.impl.mem) at every position past the end of the input (fc_activation_layout: None), at
the start (addresses the converter never writes) and again in the ReadWrite phase right after each converter write to
such an address (the converter writes 0 or X there); in a half pair only the padding slot. Hardware leaves whatever
an earlier layer left in those words; if the outputs stay bit-exact, no PE result depends on them. The RTL is not
modified."""
import os
import random

import cocotb
from cocotb.triggers import ReadOnly, ReadWrite, RisingEdge

import OpenEye_FPGA_tb as tb
from open_eye import rtl_test_utils as rtl

check = rtl.check_fc_activation_ram
counts = {"layers": 0, "addresses": 0, "deposits": 0}


async def scrambler(dut, params, layer, activations, stop_event):
    rng = random.Random(int(os.environ.get("PAD_SEED", "7")) + counts["layers"])
    counts["layers"] += 1
    tiles = layer.needed_wght_transmissions // max(1, layer.needed_psum_transmissions)
    layout = rtl.fc_activation_layout(params.NUM_GLB_IACT, params.PEs_Y, params.Clusters_Y, params.Clusters_X,
                                      layer.used_iact_per_PE, tiles, activations, params.IACT_Bitwidth)
    woh, slot_mask = params.IACT_WOH_Bitwidth, (1 << params.IACT_WOH_Bitwidth) - 1
    targets = {key: [v is None for v in value] for key, value in layout.items() if None in value}
    counts["addresses"] += len(targets)
    rams = {}
    for column in range(params.Clusters_X):
        for row in range(params.Clusters_Y):
            conv = dut.IACT_CONVERTER_X[column].IACT_CONVERTER_Y[row].iact_stream_constructor
            for bank in range(params.NUM_GLB_IACT):
                rams[(column, row, bank)] = conv.BUFFER[bank].iact_buffer_SP

    def scramble(key, word):
        ram = rams[key[:3]]
        for slot, pad in enumerate(targets[key]):
            if pad:
                word = (word & ~(slot_mask << (slot * woh))) | (rng.randint(1, 255) << (slot * woh))
        ram.impl.mem[key[3]].value = word
        counts["deposits"] += 1

    for key in targets:                                    # never-written padding addresses
        if all(targets[key]):
            scramble(key, 0)
    pending = []                                           # converter writes to padding seen at the last ReadOnly
    while not stop_event.is_set() or pending:
        await RisingEdge(dut.clk_i)
        await ReadWrite()                                  # the RAM latched last cycle's writes at this edge
        for key, data in pending:
            scramble(key, data)
        pending = []
        if stop_event.is_set():
            continue
        await ReadOnly()
        for bank_key, ram in rams.items():
            try:
                if not int(ram.wr_en_i.value):
                    continue
                key = bank_key + (int(ram.addr_i.value),)
            except ValueError:
                continue
            if key in targets:
                try:
                    data = int(ram.data_i.value)
                except ValueError:
                    data = 0
                pending.append((key, data))
    cocotb.log.info("PAD scrambler: %d layer(s), %d padding addresses, %d deposits", counts["layers"],
                    counts["addresses"], counts["deposits"])


def check_with_scrambler(dut, params, layer, activations, stop_event):
    cocotb.start_soon(scrambler(dut, params, layer, activations, stop_event))
    return check(dut, params, layer, activations, stop_event)


rtl.check_fc_activation_ram = check_with_scrambler


@cocotb.test()
async def pad_test(dut):
    await tb.start_test_fpga.func(dut)
