# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Dense output checks (2026-12-07, V3 study): cocotb module run through run_fc.py / probe_node.py. The unmodified
OpenEye_FPGA_tb, with the FC activation RAM check (rtl_test_utils.check_fc_activation_ram since D1; the live write
checker check_fc_activation_writes before, bug #5) replaced by a recorder:
every write AND every read of the converter RAMs (IACT_CONVERTER_X[c].IACT_CONVERTER_Y[r].iact_stream_constructor
.BUFFER[bank].iact_buffer_SP) is logged with the cycle and the main FSM state, so the analysis (analyse_fc.py) can tell
a checker artefact (a value written and overwritten before any read) from a real error (a wrong value that is read).
  FC_TRACE=<file>  JSON lines: first a header (parameters, input vector), then one event per RAM access:
                   ["W", cycle, state, col, row, bank, addr, v0, v1] / ["R", cycle, state, col, row, bank, addr, v0, v1]
                   (a read's values are data_o two clocks after rd_en: the converter RAM is RAM_SP Pipelined=1)
The RTL is not modified."""
import json
import os

import cocotb
from cocotb.triggers import ReadOnly, RisingEdge

import OpenEye_FPGA_tb as tb
from open_eye import rtl_test_utils


def _int(sig):
    try:
        return int(sig.value)
    except ValueError:
        return None


_calls = [0]


async def record_fc_ram(dut, params, layer, activations, stop_event=None):
    # one file per Dense layer of the run (fc_trace.jsonl, fc_trace_1.jsonl, ...); a recorder stops when the next
    # Dense layer starts its own
    call = _calls[0]
    _calls[0] += 1
    path = os.environ["FC_TRACE"]
    if call:
        path = path.replace(".jsonl", f"_{call}.jsonl")
    mask = (1 << params.IACT_Bitwidth) - 1
    woh = params.IACT_WOH_Bitwidth
    rams = []
    for col in range(params.Clusters_X):
        for row in range(params.Clusters_Y):
            conv = dut.IACT_CONVERTER_X[col].IACT_CONVERTER_Y[row].iact_stream_constructor
            for bank in range(params.NUM_GLB_IACT):
                rams.append((col, row, bank, conv.BUFFER[bank].iact_buffer_SP))
    header = {"banks": params.NUM_GLB_IACT, "pe_rows": params.PEs_Y, "rows": params.Clusters_Y,
              "cols": params.Clusters_X, "channels": layer.used_iact_per_PE,
              "wght_transmissions": layer.needed_wght_transmissions, "iact_bits": params.IACT_Bitwidth,
              "woh_bits": woh, "activations": [int(a) for a in activations], "layer": str(layer.layer_name),
              "iact_size_x": layer.iact_size_x, "filters": layer.filters,
              "psum_transmissions": getattr(layer, "needed_psum_transmissions", None),
              "diff_iact_layer": getattr(layer, "diff_iact_layer", None)}

    def split(data):
        if data is None:
            return [None, None]
        return [(data >> (slot * woh)) & mask for slot in range(2)]

    pending = []  # reads waiting for data_o: [due cycle, read cycle, state, col, row, bank, addr, mem]
    cycle = 0
    with open(path, "w") as f:
        f.write(json.dumps(header) + "\n")
        while _calls[0] == call + 1 and not (stop_event is not None and stop_event.is_set()):
            await RisingEdge(dut.clk_i)
            await ReadOnly()
            cycle += 1
            state = _int(dut.fsm_current_state)
            for item in [p for p in pending if p[0] == cycle]:
                pending.remove(item)
                f.write(json.dumps(["R"] + item[1:7] + split(_int(item[7].data_o))) + "\n")
            for col, row, bank, mem in rams:
                if _int(mem.wr_en_i):
                    f.write(json.dumps(["W", cycle, state, col, row, bank, _int(mem.addr_i)]
                                       + split(_int(mem.data_i))) + "\n")
                elif _int(mem.rd_en_i):
                    pending.append([cycle + 2, cycle, state, col, row, bank, _int(mem.addr_i), mem])
            f.flush()


# The testbench starts check_fc_activation_ram(dut, params, layer, activations, stop_event) for every Dense layer
# (Icarus, or OPENEYE_CHECK_FC_WRITES=1); record instead of checking. Before D1 (commit 71e44a5 and older) it called
# check_fc_activation_writes(dut, params, layer, activations) with OPENEYE_CHECK_FC_WRITES=1 and never stopped it:
# the run "failed" with "FC activation RAM writes incomplete" after the last layer, the trace complete.
rtl_test_utils.check_fc_activation_ram = record_fc_ram
rtl_test_utils.check_fc_activation_writes = record_fc_ram


@cocotb.test()
async def probe_test(dut):
    await tb.start_test_fpga.func(dut)
