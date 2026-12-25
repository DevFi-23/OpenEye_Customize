# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Pass probe for the P2 design (cocotb module, run through run_passes.py): the unmodified OpenEye_FPGA_tb plus a monitor
that records every change of the handshakes that decide when a compute pass can start. Observation only, Icarus.
Output passes.json: {"edges": {name: [cycle, cycle, ...]}, "psum": [[cycle, state], ...], "main": [[cycle, state], ...],
"empty": [[cycle, PEs in EMPTY], ...], "cycles": n}. An edge list alternates rise, fall, rise, ... (cycle = the first
cycle with the new value; every signal counts as 0 before the first cycle).
  wght_buf    the weight staging buffer is read (wght_buffer_en_r)            wght_en  weight words enter the PE array
  iact_en     activation words enter the PE array (iact_enable_i_oep_w)       compute  the start pulse to the PEs
  iact_rdy    all iact ready bits at OpenEye_FPGA                             wght_rdy all weight ready bits there
  psum_in     psums enter the array (psum_enable_i_reg)                       psum_out psums leave it (psum_enable_o)
  psum_tx     psum_transmitted                                                pe_run   some PE in LOADING / CALCULATING
  pe_mac      some PE multiplies (beat_valid)                                 pe_send  some PE reads out (state 8)
  pe_busy     some PE not idle"""
import json

import cocotb
from cocotb.triggers import RisingEdge

import OpenEye_FPGA_tb as tb
from open_eye import open_eye_parameters as oep


def _raw(sig):
    return sig._handle.get_signal_val_binstr


async def monitor(dut, result):
    params = oep.get_oep(1)
    beats, pe_states = [], []
    par = dut.OpenEye_Parallel
    for cx in range(params.Clusters_X):
        for cy in range(params.Clusters_Y):
            cluster = par.gen_x[cx].gen_y[cy].OpenEye_Cluster.pe_cluster
            for x in range(params.PEs_X):
                for y in range(params.PEs_Y):
                    pe = cluster.gen_X[x].gen_Y[y].pe
                    beats.append(_raw(pe.beat_valid))
                    pe_states.append(_raw(pe.current_state_computing))
    pp = dut.psum_pipeline_inst
    psum_sig, main_sig = _raw(pp.fsm_psum_current_state), _raw(dut.fsm_current_state)
    any_of = {"wght_buf": _raw(dut.wght_buffer_en_r), "wght_en": _raw(dut.wght_enable_i_reg),
              "iact_en": _raw(dut.iact_enable_i_oep_w), "compute": _raw(par.compute_cluster_i_reg),
              "psum_in": _raw(dut.psum_enable_i_reg), "psum_out": _raw(dut.psum_enable_o),
              "psum_tx": _raw(dut.psum_transmitted)}
    all_of = {"iact_rdy": _raw(dut.iact_ready_o_oep_w), "wght_rdy": _raw(dut.wght_ready_o_reg)}
    names = list(any_of) + list(all_of) + ["pe_run", "pe_mac", "pe_send", "pe_busy"]
    edges = result["edges"]
    last = {}
    for n in names:
        edges[n] = []
        last[n] = False
    cycle, last_psum, last_main, last_empty = 0, None, None, 0
    while True:
        await RisingEdge(dut.clk_i)
        main = main_sig()
        if main != last_main:
            result["main"].append([cycle, main])
            last_main = main
        if main in ("1010", "1011"):        # WAIT_FOR_RESULTS, RECEIVE_PSUMS_TO_IACT
            now = {n: "1" in r() for n, r in any_of.items()}
            for n, r in all_of.items():
                v = r()
                now[n] = "0" not in v and "x" not in v
            st = [s() for s in pe_states]
            now["pe_run"] = any(s in ("0001", "0010", "0011", "0100", "0101", "0110") for s in st)
            now["pe_send"] = "1000" in st
            now["pe_busy"] = any(s != "0000" for s in st)
            now["pe_mac"] = any(b() == "1" for b in beats)
            empty = st.count("1001")
            if empty != last_empty:
                result["empty"].append([cycle, empty])
                last_empty = empty
            for n in names:
                if now[n] != last[n]:
                    edges[n].append(cycle)
                    last[n] = now[n]
            psum = psum_sig()
            if psum != last_psum:
                result["psum"].append([cycle, psum])
                last_psum = psum
        cycle += 1
        result["cycles"] = cycle


@cocotb.test()
async def probe_test(dut):
    result = {"edges": {}, "psum": [], "main": [], "empty": [], "cycles": 0}
    cocotb.start_soon(monitor(dut, result))
    try:
        await tb.start_test_fpga.func(dut)
    finally:
        with open("passes.json", "w") as f:
            json.dump(result, f)
