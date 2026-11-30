"""Tag / column probe for the P-B interface checks (cocotb module, run through run_tags.py): the unmodified
OpenEye_FPGA_tb plus a monitor. Observation only, no RTL or testbench logic changed.

For every PE of the 2 x 2 clusters (4 columns x 3 rows) it records, for its first two passes:
  * the iact words entering the PE (mux_iact_a_o_w when mux_iact_b_o_w), as 12-bit sub-words;
  * every write of the iact data SPad (address, tag = bits [11:8], value = bits [7:0]) and of the iact address SPad;
  * every write of the weight address SPad;
  * for the compute cycles of PE (cluster 0 0, column 1, row 0) and (cluster 0 0, column 2, row 1): the iact data SPad
    output (tag, value), the weight address SPad address and the weight data SPad address, per cycle.
Output: tags.json in the simulation directory."""
import json

import cocotb
from cocotb.triggers import RisingEdge

import OpenEye_FPGA_tb as tb

TRACE = {(0, 0, 1, 0), (0, 0, 2, 1)}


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


async def monitor(dut, rec):
    pes = _pes(dut)
    state = {k: {"pass": -1, "last": 0} for k in pes}
    for k in pes:
        rec[str(k)] = []
    cycle = 0
    while True:
        await RisingEdge(dut.clk_i)
        cycle += 1
        for k, pe in pes.items():
            st = state[k]
            cur = _int(pe.current_state_computing)
            if cur is not None and st["last"] == 0 and cur in (1, 9):       # IDLE -> LOADING_1 / EMPTY_PASS
                st["pass"] += 1
                rec[str(k)].append({"start": cycle, "state": cur, "iact_in": [], "iact_w": [], "iact_addr_w": [],
                                    "wght_addr_w": [], "trace": []})
            if cur is not None:
                st["last"] = cur
            p = st["pass"] + 1        # writes before a pass start belong to the next pass
            if p > 1:
                continue
            while len(rec[str(k)]) <= p:
                rec[str(k)].append({"start": None, "state": None, "iact_in": [], "iact_w": [], "iact_addr_w": [],
                                    "wght_addr_w": [], "trace": []})
            slot = rec[str(k)][p]
            if _int(pe.mux_iact_b_o_w) == 1:
                w = _int(pe.mux_iact_a_o_w)
                slot["iact_in"].append([cycle, None if w is None else [(w >> (12 * i)) & 0xFFF for i in range(2)]])
            if _int(pe.second_spad_iact_en_w) == 1:
                d = _int(pe.second_spad_iact_data_w)
                slot["iact_w"].append([cycle, _int(pe.second_spad_iact_addr_w), None if d is None else d >> 8,
                                       None if d is None else d & 0xFF])
            if _int(pe.first_spad_iact_en_w) == 1:
                slot["iact_addr_w"].append([cycle, _int(pe.first_spad_iact_addr_w), _int(pe.first_spad_iact_data_w)])
            if _int(pe.first_spad_wght_en_w) == 1:
                slot["wght_addr_w"].append([cycle, _int(pe.first_spad_wght_addr_w), _int(pe.first_spad_wght_data_w)])
        for k in TRACE:
            if k not in pes:
                continue
            pe, st = pes[k], state[k]
            if st["pass"] in (0, 1) and st["last"] in (1, 2, 3, 4, 5, 6, 7):
                d = _int(pe.iact_data_SPad_data_r)
                rec[str(k)][st["pass"]]["trace"].append(
                    [cycle, st["last"], _int(pe.iact_data_SPad_addr), None if d is None else d >> 8,
                     None if d is None else d & 0xFF, _int(pe.wght_addr_SPad_addr), _int(pe.wght_addr_SPad_data_r),
                     _int(pe.wght_data_SPad_addr), _int(pe.values_valid)])


@cocotb.test()
async def probe_test(dut):
    rec = {}
    cocotb.start_soon(monitor(dut, rec))
    try:
        await tb.start_test_fpga.func(dut)
    finally:
        with open("tags.json", "w") as f:
            json.dump(rec, f)
