# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Runner of the hdl/pe_mac_unit.v testbench (pe_mac_unit_tb.py), step S2.1 of the sparsity split
(doc/experiments/2026-12-01_s2_1_pe_mac_unit.md). Icarus, a few seconds per case.

  PARALLEL_MACS 1, 2 (the FPGA build), 4; PSUM_ADDR 32 (the FPGA build) and 8 (more address repeats);
  per configuration 3 seeds of 40 random passes, plus one run per address pattern alone.
Usage: venv/bin/python -m pytest -q test/cocotb_pe_b/test_pe_mac_unit.py"""
import os
import sys

import pytest
import cocotb_test.simulator

from open_eye import hdl_dir, test_dir

tests_dir = os.path.abspath(os.path.dirname(__file__))
sys.path.insert(0, tests_dir)

SOURCES = ["pe_mac_unit.v", "SPad_DP.v", "RAM_DP.v", "RAM_DP_generic.v", "multiplier.v", "adder.v", "adder_tree.v"]


def _run(request, parameters, env):
    nodeid = request.node.nodeid.replace("::", "_").replace("/", "_").replace("[", "_").replace("]", "_")
    target_dir = os.path.join(test_dir, ".temp", nodeid)
    os.makedirs(target_dir, exist_ok=True)
    cocotb_test.simulator.run(
        python_search=[tests_dir],
        verilog_sources=[os.path.join(hdl_dir, f) for f in SOURCES],
        toplevel="pe_mac_unit",
        module="pe_mac_unit_tb",
        sim_build=target_dir,
        testcase="test_random",
        parameters=parameters,
        force_compile=True,
        simulator="icarus",
        extra_env=env,
    )


@pytest.mark.parametrize("seed", [1, 2, 3])
@pytest.mark.parametrize("psum_addr", [32, 8])
@pytest.mark.parametrize("pm", [1, 2, 4])
def test_random_passes(pm, psum_addr, seed, request):
    _run(request, {"PARALLEL_MACS": pm, "PSUM_ADDR": psum_addr}, {"SEED": str(seed), "PASSES": "40"})


@pytest.mark.parametrize("pattern", ["same", "narrow", "dense", "wide"])
def test_one_pattern(pattern, request):
    _run(request, {"PARALLEL_MACS": 2, "PSUM_ADDR": 32}, {"SEED": "7", "PASSES": "30", "PATTERNS": pattern})
