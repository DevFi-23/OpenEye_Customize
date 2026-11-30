"""Pass-boundary probe for the P-B interface checks (cocotb module, run through run_ready.py): the unmodified
OpenEye_FPGA_tb plus a monitor. Observation only. For every PE it records, per pass: the cycle it leaves CALCULATING
for WAIT_TO_SEND_PSUM (7), the last cycle of that pass in which a psum SPad write is enabled while the FSM is in
WAIT_TO_SEND_PSUM (the MAC pipeline draining), and the first cycle psum_enable_i is high afterwards (the psum FSM starts
reading the PE out). Output: ready.json with the gaps (drain end - entry, read-out start - entry)."""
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


async def monitor(dut, gaps):
    pes = _pes(dut)
    st = {k: {"last": 0, "entry": None, "drain": None} for k in pes}
    cycle = 0
    while True:
        await RisingEdge(dut.clk_i)
        cycle += 1
        for k, pe in pes.items():
            s = st[k]
            cur = _int(pe.current_state_computing)
            if cur == 7 and s["last"] == 6:
                s["entry"], s["drain"] = cycle, None
            if cur == 7 and s["entry"] is not None:
                if any(_int(pe.psum_data_SPad_en_w_i[i]) == 1 for i in range(2)):
                    s["drain"] = cycle
            if s["entry"] is not None and _int(pe.psum_enable_i) == 1:
                gaps.append({"pe": list(k), "entry": s["entry"],
                             "drain": None if s["drain"] is None else s["drain"] - s["entry"],
                             "readout": cycle - s["entry"]})
                s["entry"] = None
            s["last"] = cur if cur is not None else s["last"]


@cocotb.test()
async def probe_test(dut):
    gaps = []
    cocotb.start_soon(monitor(dut, gaps))
    try:
        await tb.start_test_fpga.func(dut)
    finally:
        with open("ready.json", "w") as f:
            json.dump(gaps, f)
