"""Cycle trace of chosen passes of one PE (step S2.0: what causes the 1-cycle bubbles of Table 3 cr8_x4). Cocotb module,
run through run_bubbles.py with S20_PROBE=trace_probe. Observation only.

S20_TRACE_PE = "cx,cy,x,y" and S20_TRACE_STARTS = "c1,c2,...": absolute pass start cycles (LOADING_1 entry, as in
bubbles.json). From each start, 40 cycles are sampled at every rising clock edge: state, values_valid, the iact data SPad
address and output (tag = bits 11:8, value = 7:0), the weight address SPad address and output, the weight data SPad
address, and the sparse FSM registers wght_data_vec, wght_data_start, wght_data_end, wght_addr_vec, next_iact,
fast_cycle, iact_oh_delay_1/2. Output trace.json in the simulation directory."""
import json
import os

import cocotb
from cocotb.triggers import RisingEdge, Timer
from cocotb.utils import get_sim_steps, get_sim_time

import OpenEye_FPGA_tb as tb

WINDOW = 40


def _int(sig):
    try:
        return int(sig.value)
    except (ValueError, AttributeError):
        return None


async def tracer(dut, out):
    cx, cy, x, y = (int(v) for v in os.environ["S20_TRACE_PE"].split(","))
    starts = sorted(int(v) for v in os.environ["S20_TRACE_STARTS"].split(","))
    pe = dut.OpenEye_Parallel.gen_x[cx].gen_y[cy].OpenEye_Cluster.pe_cluster.gen_X[x].gen_Y[y].pe
    fsm = pe.gen_sparse_fsm
    period = get_sim_steps(int(os.environ["CLOCK_LEN"]), os.environ["CLOCK_UNIT"])
    for s in starts:
        now = get_sim_time("step") // period
        if s - 2 > now:
            await Timer((s - 2 - now) * period, unit="step")
        rows = []
        while get_sim_time("step") // period < s + WINDOW:
            await RisingEdge(dut.clk_i)
            c = get_sim_time("step") // period
            if c < s:
                continue
            d = _int(pe.iact_data_SPad_data_r)
            rows.append([c - s, _int(pe.current_state_computing), _int(pe.values_valid),
                         _int(pe.iact_data_SPad_addr), None if d is None else d >> 8, None if d is None else d & 0xFF,
                         _int(pe.wght_addr_SPad_addr), _int(pe.wght_addr_SPad_data_r), _int(pe.wght_data_SPad_addr),
                         _int(fsm.wght_data_vec if hasattr(fsm, "wght_data_vec") else pe.wght_data_vec),
                         _int(fsm.wght_data_start), _int(fsm.wght_data_end), _int(fsm.wght_addr_vec),
                         _int(fsm.next_iact), _int(pe.fast_cycle), _int(fsm.iact_oh_delay_1),
                         _int(fsm.iact_oh_delay_2)])
        out[str(s)] = rows


@cocotb.test()
async def probe_test(dut):
    out = {"columns": ["dt", "state", "valid", "iact_addr", "tag", "iact", "waddr_addr", "waddr_data", "wdata_addr",
                       "wght_data_vec", "wght_data_start", "wght_data_end", "wght_addr_vec", "next_iact", "fast_cycle",
                       "iact_oh_d1", "iact_oh_d2"]}
    cocotb.start_soon(tracer(dut, out))
    try:
        await tb.start_test_fpga.func(dut)
    finally:
        with open("trace.json", "w") as f:
            json.dump(out, f)
