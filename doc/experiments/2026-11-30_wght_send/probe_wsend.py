"""Weight-send probe (cocotb module, run through run_wsend.py): the unmodified OpenEye_FPGA_tb plus a monitor. At every
rising clock edge it takes the profiler's phase (main FSM state, psum FSM state, as rtl_test_utils.profile_phase) and,
inside the compute phase, counts the cycles in which the weight staging buffer streams rows to the PEs
(wght_buffer_en_r = 1, Process 5 of OpenEye_FPGA.v), the number of such weight sends (rising edges of wght_buffer_en_r)
and the cycles in which some weight GLB is enabled (wght_enable_i_reg != 0). It also histograms the compute-FSM state
(current_state_computing) of all 48 PEs (PE-cycles) over the compute phase and over the weight-send cycles. Output: wsend.json in
the simulation directory. Observation only: no RTL and no testbench logic changed."""
import json

import cocotb
from cocotb.triggers import RisingEdge

import OpenEye_FPGA_tb as tb


def _int(sig):
    try:
        return int(sig.value)
    except (ValueError, AttributeError):
        return None


def _pes(dut):
    """current_state_computing of every PE (2 x 2 clusters x 4 columns x 3 rows at CR 2 X 4 Y 3)."""
    pes = []
    for cx in range(2):
        for cy in range(2):
            for x in range(4):
                for y in range(3):
                    try:
                        pes.append(dut.OpenEye_Parallel.gen_x[cx].gen_y[cy].OpenEye_Cluster.pe_cluster.gen_X[x]
                                   .gen_Y[y].pe.current_state_computing)
                    except (AttributeError, IndexError):
                        pass
    return pes


async def monitor(dut, layers):
    pp = dut.psum_pipeline_inst
    pes = _pes(dut)
    cur = None
    last_main, last_en = None, 0
    while True:
        await RisingEdge(dut.clk_i)
        main, psum = _int(dut.fsm_current_state), _int(pp.fsm_psum_current_state)
        if main == 1 and last_main != 1:
            cur = {"compute": 0, "wght_send_cycles": 0, "wght_sends": 0, "wght_enable_cycles": 0, "total": 0,
                   "passes": [], "pe_states_compute": {}, "pe_states_wsend": {}}
            layers.append(cur)
        last_main = main
        if cur is None:
            continue
        cur["total"] += 1
        compute = main == 10 or (main == 11 and psum in (1, 2, 3))
        en = _int(dut.wght_buffer_en_r) or 0
        # pass timeline: a weight send starts (rising wght_buffer_en_r), the iact words of the pass enter the PE
        # array (iact_enable_i_oep_w != 0), compute_reg pulses (the PEs start), the next send starts
        if en and not last_en:
            cur["passes"].append({"send_start": cur["total"], "send_end": None, "iact_last": None, "compute": None})
        if cur["passes"]:
            p = cur["passes"][-1]
            if last_en and not en and p["send_end"] is None:
                p["send_end"] = cur["total"]
            if (_int(dut.iact_enable_i_oep_w) or 0) != 0 and p["compute"] is None:
                p["iact_last"] = cur["total"]
            if (_int(dut.compute_reg) or 0) and p["compute"] is None:
                p["compute"] = cur["total"]
        if compute:
            cur["compute"] += 1
            for h in pes:
                st = str(_int(h))
                cur["pe_states_compute"][st] = cur["pe_states_compute"].get(st, 0) + 1
                if en:
                    cur["pe_states_wsend"][st] = cur["pe_states_wsend"].get(st, 0) + 1
            if en:
                cur["wght_send_cycles"] += 1
                if not last_en:
                    cur["wght_sends"] += 1
            if (_int(dut.wght_enable_i_reg) or 0) != 0:
                cur["wght_enable_cycles"] += 1
        last_en = en


@cocotb.test()
async def probe_test(dut):
    layers = []
    cocotb.start_soon(monitor(dut, layers))
    try:
        await tb.start_test_fpga.func(dut)
    finally:
        with open("wsend.json", "w") as f:
            json.dump(layers, f)
