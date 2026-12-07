# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Runner for the ring_buffer_pipelined testbench (bug #27, doc/experiments/2026-12-07_bug27.md): rings of 1 to 32
entries (ADDR_WIDTH 5 as in OpenEye_FPGA; N = pooled row length = pooling input width / 2).

Usage (from the repository root):
  venv/bin/python -m pytest -q test/cocotb_ring_buffer/test_ring_buffer.py
"""
import os
import sys

import pytest
import cocotb_test.simulator

from open_eye import hdl_dir, test_dir

tests_dir = os.path.abspath(os.path.dirname(__file__))
sys.path.insert(0, tests_dir)


def run_ring(entries, nodeid, source=None):
    """Simulate ring_buffer_pipelined (hdl/, or the file `source`) with `entries` entries; raises on a wrong cycle."""
    target_dir = os.path.join(test_dir, ".temp", nodeid)
    os.makedirs(target_dir, exist_ok=True)
    cocotb_test.simulator.run(
        python_search=[tests_dir],
        verilog_sources=[source or os.path.join(hdl_dir, "ring_buffer_pipelined.v"),
                         os.path.join(hdl_dir, "RAM_DP.v"), os.path.join(hdl_dir, "RAM_DP_generic.v")],
        toplevel="ring_buffer_pipelined",
        module="ring_buffer_tb",
        sim_build=target_dir,
        testcase="test_delay_loop",
        parameters={"ADDR_WIDTH": 5, "DATA_WIDTH": 32},
        force_compile=True,
        simulator="icarus",
        extra_env={"RING_ENTRIES": str(entries)},
    )


@pytest.mark.parametrize("entries", [1, 2, 3, 4, 5, 7, 14, 32])
def test_ring_buffer(entries, request):
    nodeid = request.node.nodeid.replace("::", "_").replace("/", "_").replace("[", "_").replace("]", "_")
    run_ring(entries, nodeid)
