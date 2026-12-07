"""Bug #27 probe (cocotb module, run through run27.py): the unmodified OpenEye_FPGA_tb plus a per-cycle trace of the
max-pooling ring buffer (ring_buffer_pipelined_inst) in the states MAXPOOLING_READ / _SEND / _WAIT.
  B27_TRACE=<file>  one line per clock edge (values after the edge): state, fsm_cycle, iact_converter_cycles,
                    ready (pooling_buffer_enable), wr_ptr, rd_ptr, limit_i, data_i (pooling_buffer_new_flat),
                    data_o (pooling_buffer_old_flat), finished_cycles_iact, iact buffer write enables
The RTL is not modified."""
import os

import cocotb
from cocotb.triggers import ReadOnly, RisingEdge

import OpenEye_FPGA_tb as tb

STATES = {12: "READ", 13: "SEND", 14: "WAIT"}


def _v(sig):
    s = str(sig.value)
    try:
        return int(sig.value)
    except ValueError:
        return s


def _bytes(sig):
    s = str(sig.value)
    if any(c not in "01" for c in s):
        return "x" * (len(s) // 8)
    v = int(s, 2)
    n = len(s) // 8
    return "/".join(str(((v >> (8 * i)) & 0xFF) - (256 if (v >> (8 * i)) & 0x80 else 0)) for i in range(n))


async def trace_pool(dut, path):
    rb = dut.ring_buffer_pipelined_inst
    cycle = 0
    with open(path, "w") as f:
        f.write("cycle state fc icc ready wr rd limit data_i data_o fin en_w\n")
        while True:
            await RisingEdge(dut.clk_i)
            await ReadOnly()
            cycle += 1
            st = _v(dut.fsm_current_state)
            if st not in STATES:
                continue
            f.write(f"{cycle} {STATES[st]} {_v(dut.fsm_cycle)} {_v(dut.iact_converter_cycles)} "
                    f"{_v(dut.pooling_buffer_enable)} {_v(rb.wr_ptr)} {_v(rb.rd_ptr)} {_v(rb.limit_i)} "
                    f"{_bytes(dut.pooling_buffer_new_flat)} {_bytes(dut.pooling_buffer_old_flat)} "
                    f"{_v(dut.finished_cycles_iact)} {dut.iact_buffer_en_w.value}\n")


@cocotb.test()
async def probe_test(dut):
    if os.environ.get("B27_TRACE"):
        cocotb.start_soon(trace_pool(dut, os.environ["B27_TRACE"]))
    await tb.start_test_fpga.func(dut)
