"""Psum-path probe for the P-B interface checks (cocotb module, run through run_psum.py): the unmodified OpenEye_FPGA_tb
plus a monitor. Observation only. Over the compute cycles (CALCULATING and WAIT_TO_SEND_PSUM) of every PE and lane it
counts: MAC beats (multiplier enabled: values_valid), psum SPad writes actually done (psum_data_SPad_en_w_i), writes
requested but suppressed because the read port hits the same address in the same cycle (en_w & en_r & addr_w ==
addr_r, PE.v line 918), and the cycles in which the distance-1 forward (reuse_adder_data) and the distance-2 forward
(reuse_psum_spad) are both active for a lane. Output: psum.json."""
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
    out = {}
    for cx in range(2):
        for cy in range(2):
            for x in range(4):
                for y in range(3):
                    try:
                        out[(cx, cy, x, y)] = (dut.OpenEye_Parallel.gen_x[cx].gen_y[cy].OpenEye_Cluster.pe_cluster
                                               .gen_X[x].gen_Y[y].pe)
                    except (AttributeError, IndexError):
                        pass
    return out


async def monitor(dut, tot):
    pes = _pes(dut)
    while True:
        await RisingEdge(dut.clk_i)
        for pe in pes.values():
            st = _int(pe.current_state_computing)
            if st not in (6, 7):
                continue
            if _int(pe.values_valid) == 1 and st == 6:
                tot["mac_beats"] += 1
            for lane in range(2):
                en_w = _int(pe.psum_data_SPad_en_w[lane])
                en_r = _int(pe.psum_data_SPad_en_r[lane])
                aw, ar = _int(pe.psum_spad_addr_w[lane]), _int(pe.psum_spad_addr_r[lane])
                if _int(pe.psum_data_SPad_en_w_i[lane]) == 1:
                    tot["writes"] += 1
                elif en_w == 1 and en_r == 1 and aw == ar:
                    tot["suppressed"] += 1
                # reuse_adder_data[lane][lane] (PE.v line 868), recomputed: the 2-D wire is not reachable from cocotb
                fa = aw is not None and aw == _int(pe.psum_spad_addr_delay[lane]) and st != 8
                fr = _int(pe.reuse_psum_spad[lane]) == 1
                tot["fwd_d1"] += fa
                tot["fwd_d2"] += fr
                tot["fwd_both"] += fa and fr


@cocotb.test()
async def probe_test(dut):
    tot = dict(mac_beats=0, writes=0, suppressed=0, fwd_d1=0, fwd_d2=0, fwd_both=0)
    cocotb.start_soon(monitor(dut, tot))
    try:
        await tb.start_test_fpga.func(dut)
    finally:
        with open("psum.json", "w") as f:
            json.dump(tot, f)
