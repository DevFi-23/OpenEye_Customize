# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Negative control of the FC activation RAM check (D1, 2026-12-07): cocotb module run through run_neg.py. The
unmodified OpenEye_FPGA_tb and check_fc_activation_ram, plus a forcer started at the same time as the check: it
corrupts ONE write of one converter RAM (bit 0 of the first activation of the word) with a VPI force on data_i,
from the ReadWrite phase of the rising edge after which the write is visible to that of the rising edge at which the
RAM latches it (the check samples data_i in that window, the RAM at its end). The RTL is not modified.
  NEG_BANK, NEG_CYCLE  bank of converter (0, 0) and cycle (counted from the start of the check, as check and probe
                       count them) of the write to corrupt; the word is that of the cycle before (the same address is
                       written in consecutive cycles: the converter writes all banks while it fills them one by one)
  NEG_MODE             none (no force) / force"""
import os

import cocotb
from cocotb.handle import Force, Release
from cocotb.triggers import ReadOnly, ReadWrite, RisingEdge

import OpenEye_FPGA_tb as tb
from open_eye import rtl_test_utils

check = rtl_test_utils.check_fc_activation_ram


async def forcer(dut, bank, target):
    ram = dut.IACT_CONVERTER_X[0].IACT_CONVERTER_Y[0].iact_stream_constructor.BUFFER[bank].iact_buffer_SP
    cycle, word = 0, None
    while True:
        await RisingEdge(dut.clk_i)
        cycle += 1
        if cycle == target - 1:
            await ReadOnly()
            word = int(ram.data_i.value)
            cocotb.log.info("NEG cycle %d: bank %d wr_en %s addr %s word 0x%x", cycle, bank, ram.wr_en_i.value,
                            ram.addr_i.value, word)
        elif cycle == target:
            # in the ReadWrite phase: after the RAM latched the write of the cycle before at this edge (a force made in
            # the RisingEdge callback takes effect at once, before the RAM's always block), before the check samples
            await ReadWrite()
            ram.data_i.value = Force(word ^ 1)
            await ReadOnly()
            cocotb.log.info("NEG cycle %d: bank %d wr_en %s addr %s word 0x%x (forced, was 0x%x)", cycle, bank,
                            ram.wr_en_i.value, ram.addr_i.value, int(ram.data_i.value), word)
            await RisingEdge(dut.clk_i)
            await ReadWrite()       # the RAM has latched the forced word at this edge
            ram.data_i.value = Release()
            return


def check_with_force(dut, params, layer, activations, stop_event):
    if os.environ.get("NEG_MODE", "none") == "force":
        cocotb.start_soon(forcer(dut, int(os.environ["NEG_BANK"]), int(os.environ["NEG_CYCLE"])))
    return check(dut, params, layer, activations, stop_event)


rtl_test_utils.check_fc_activation_ram = check_with_force


@cocotb.test()
async def neg_test(dut):
    await tb.start_test_fpga.func(dut)
