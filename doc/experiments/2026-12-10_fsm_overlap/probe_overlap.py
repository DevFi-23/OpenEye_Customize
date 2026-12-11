# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Overlap probe (cocotb module, run through run_probe.py): the unmodified OpenEye_FPGA_tb plus a monitor that samples,
at every rising clock edge, which units of the accelerator are busy, so that the overlap of the work inside a phase
and between phases can be measured (doc/experiments/2026-12-10_fsm_overlap.md). Observation only: no RTL and no
testbench logic changed; Icarus (Verilator does not expose the internal signals).

Busy flags (one bit each, per cycle; the signals of OpenEye_FPGA.v / psum_pipeline.v / pe_b.v):
  dma_in      a DMA input word accepted (enable_dma_i_reg & ready_dma_o)
  dma_out     a result word leaves (enable_dma_o & ready_dma_i)
  convert     the main FSM drives the iact converters (CONVERT_IACT, state 8)
  iact_send   iact words enter the PE array (iact_enable_i_oep_w != 0, converters -> array)
  wght_send   the weight staging buffer streams rows to the PEs (wght_buffer_en_r, Process 5)
  pe_load     PE (0, 0) of some cluster is loading a pass (pe_b state 1-5)
  pe_mac      some PE multiplies (pe_b beat_valid: a beat enters pe_mac_unit)
  psum_read   psums leave the PE array into the psum buffer (psum_enable_o != 0)
  quantize    the psum FSM requantizes and hands results to the write-back (SEND_PSUM_TO_IACT, state 6)
  iact_write  a word is written into the iact buffer (some iact_buffer_en_w; DMA load, write-back, pooling)
  pool        max pooling (main FSM states 12-14)
Per layer (a layer starts at every entry into GET_PARAMETERS, as in the profiler) the cycles are counted per profiler
phase (rtl_test_utils.profile_phase) and bit mask of busy units ("<phase>:<mask>"); analyse_overlap.py derives the busy
cycles of every unit, the co-busy cycles of every pair and the number of units busy at once. The passes of the compute
phase (a pass starts with a rising wght_buffer_en_r) keep their start, length, mask counts and the first / last cycle
of weight send, iact send, MAC, psum read, quantize. The first PASSES_KEPT passes of every layer are also kept cycle
by cycle (mask + number of PEs in MAC). To keep Icarus fast, the 48 beat_valid are read only in the main states 10 / 11
(stopping at the first busy PE outside the kept passes), pe_load is read from PE (0, 0) of every cluster, and the iact
buffer write enables only in the states that write the buffer (3, 11 with psum state 0 / 4 / 6, 12-14).
The main / psum FSM states are kept run-length encoded for the whole run. Output: overlap.json in the simulation
directory."""
import json

import cocotb
from cocotb.triggers import RisingEdge

import OpenEye_FPGA_tb as tb
from open_eye import open_eye_parameters as oep
from open_eye import rtl_test_utils

FLAGS = ["dma_in", "dma_out", "convert", "iact_send", "wght_send", "pe_load", "pe_mac", "psum_read", "quantize",
         "iact_write", "pool"]
BIT = {f: 1 << i for i, f in enumerate(FLAGS)}
PASSES_KEPT = 3


def _raw(sig):
    """The bound low-level reader of a signal: returns its value as a bit string ('0' / '1' / 'x' per bit). Much faster
    than sig.value, which builds a Logic / LogicArray object on every read."""
    return sig._handle.get_signal_val_binstr


def _num(read):
    v = read()
    try:
        return int(v, 2)
    except ValueError:      # X / Z
        return 0


def _pes(dut, params):
    """beat_valid of every pe_b (a beat enters pe_mac_unit: a multiplication) and current_state_computing of PE
    (0, 0) of every cluster (the pe_load flag: all PEs of a pass load together)."""
    beats, states = [], []
    for cx in range(params.Clusters_X):
        for cy in range(params.Clusters_Y):
            cluster = dut.OpenEye_Parallel.gen_x[cx].gen_y[cy].OpenEye_Cluster.pe_cluster
            states.append(cluster.gen_X[0].gen_Y[0].pe.current_state_computing)
            for x in range(params.PEs_X):
                for y in range(params.PEs_Y):
                    beats.append(cluster.gen_X[x].gen_Y[y].pe.beat_valid)
    return beats, states


async def monitor(dut, result):
    """Per cycle one bit mask of the busy units; counts per (phase, mask) per layer and per pass. Reads the PE signals
    only in the compute states 10 / 11 and the iact buffer write enables only in the states that write it (cost)."""
    params = oep.get_oep(1)
    beats, pe_states = _pes(dut, params)
    beats = [_raw(b) for b in beats]
    pe_states = [_raw(st) for st in pe_states]
    # the write enables of the iact buffer cells (IACT_RAM_CELLS of them): take elements until there are no more; an
    # empty list would silently drop the iact_write flag (a fixed range(32) did on this platform, 2026-12-10)
    cells = []
    for a in range(64):
        try:
            cells.append(_raw(dut.iact_buffer_en_w[a]))
        except (IndexError, AttributeError, KeyError):
            break
    if not cells:
        raise RuntimeError("probe_overlap: iact_buffer_en_w not reachable")
    result["iact_cells"] = len(cells)
    pp = dut.psum_pipeline_inst
    psum_sig, main_sig = _raw(pp.fsm_psum_current_state), _raw(dut.fsm_current_state)
    en_i, rdy_o, en_o, rdy_i = (_raw(dut.enable_dma_i_reg), _raw(dut.ready_dma_o), _raw(dut.enable_dma_o),
                                _raw(dut.ready_dma_i))
    iact_en, wght_en_r, psum_en = _raw(dut.iact_enable_i_oep_w), _raw(dut.wght_buffer_en_r), _raw(dut.psum_enable_o)
    layers = result["layers"]
    states = result["states"]           # [cycle, main, psum] at every change
    started = False
    cycle = 0
    last_main = last_psum = None
    last_wsend = 0
    cur = None
    profile_phase = rtl_test_utils.profile_phase
    while True:
        await RisingEdge(dut.clk_i)
        accepted = int(en_i() == "1" and rdy_o() == "1")
        if not started:
            if not accepted:
                continue
            started = True
        main, psum = _num(main_sig), _num(psum_sig)
        out_word = int(en_o() == "1" and rdy_i() == "1")
        phase = profile_phase(main, psum, out_word)
        if (main == 1 and last_main != 1) or cur is None:
            cur = {"index": len(layers), "start_cycle": cycle, "masks": {}, "passes": [], "kept": []}
            layers.append(cur)
        if (main, psum) != (last_main, last_psum):
            states.append([cycle, main, psum])
        last_main, last_psum = main, psum

        mask = 0
        if accepted:
            mask |= BIT["dma_in"]
        if out_word:
            mask |= BIT["dma_out"]
        if main == 8:
            mask |= BIT["convert"]
        if 12 <= main <= 14:
            mask |= BIT["pool"]
        if psum == 6:
            mask |= BIT["quantize"]
        if "1" in iact_en():
            mask |= BIT["iact_send"]
        wsend = int(wght_en_r() == "1")
        if wsend:
            mask |= BIT["wght_send"]
        if "1" in psum_en():
            mask |= BIT["psum_read"]
        keep = bool(cur["passes"]) and len(cur["passes"]) <= PASSES_KEPT
        macs = 0
        if main in (10, 11):
            for st in pe_states:
                if 1 <= _num(st) <= 5:
                    mask |= BIT["pe_load"]
                    break
            if keep:
                macs = sum(b() == "1" for b in beats)
                if macs:
                    mask |= BIT["pe_mac"]
            else:
                for b in beats:
                    if b() == "1":
                        mask |= BIT["pe_mac"]
                        break
        if cells and (main in (3, 12, 13, 14) or (main == 11 and psum in (0, 4, 6))):
            for c in cells:
                if c() == "1":
                    mask |= BIT["iact_write"]
                    break
        key = phase + ":" + str(mask)
        cur["masks"][key] = cur["masks"].get(key, 0) + 1

        # passes of the compute phase: a pass starts with a rising wght_buffer_en_r
        if wsend and not last_wsend:
            cur["passes"].append({"start": cycle, "cycles": 0, "masks": {}, "first": {}, "last": {}})
            if len(cur["passes"]) <= PASSES_KEPT:
                cur["kept"].append({"start": cycle, "bits": [], "macs": [], "phase": []})
        last_wsend = wsend
        if cur["passes"]:
            p = cur["passes"][-1]
            p["cycles"] += 1
            m = str(mask)
            p["masks"][m] = p["masks"].get(m, 0) + 1
            if mask:
                rel = cycle - p["start"]
                for f in ("wght_send", "iact_send", "pe_mac", "psum_read", "quantize"):
                    if mask & BIT[f]:
                        p["first"].setdefault(f, rel)
                        p["last"][f] = rel
            if len(cur["passes"]) <= PASSES_KEPT:
                k = cur["kept"][-1]
                k["bits"].append(mask)
                k["macs"].append(macs)
                k["phase"].append(phase)
        cycle += 1
        result["cycles"] = cycle
        if cycle % 50000 == 0:
            _dump(result)


def _dump(result):
    with open("overlap.json", "w") as f:
        json.dump(result, f)


@cocotb.test()
async def probe_test(dut):
    result = {"flags": FLAGS, "layers": [], "states": [], "cycles": 0}
    cocotb.start_soon(monitor(dut, result))
    try:
        await tb.start_test_fpga.func(dut)
    finally:
        _dump(result)
