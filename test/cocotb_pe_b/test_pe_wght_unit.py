# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Runner of the hdl/pe_wght_unit.v testbench (pe_wght_unit_tb.py), step S2.3 of the sparsity split
(doc/experiments/2026-12-01_s2_3_pe_wght_unit.md). Icarus.

  WGHT_SPARSITY_EN 1 (CSC, and raw passes) and 0 (dense), PARALLEL_MACS 2 (the encoder's), the FPGA SPad sizes
  (WGHT_DATA_ADDR 192, WGHT_ADDR_ADDR 64, PSUM_ADDR 32); 4 seeds of 50 random passes each.
Usage: venv/bin/python -m pytest -q test/cocotb_pe_b/test_pe_wght_unit.py"""
import os
import sys

import pytest
import cocotb_test.simulator

from open_eye import hdl_dir, test_dir

tests_dir = os.path.abspath(os.path.dirname(__file__))
sys.path.insert(0, tests_dir)

SOURCES = ["pe_wght_unit.v", "data_pipeline_wght.v", "SPad_SP.v", "RAM_SP.v", "RAM_SP_generic.v"]


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
@pytest.mark.parametrize("sparse", [1, 0])
def test_random_passes(sparse, seed, request):
    nodeid = request.node.nodeid.replace("::", "_").replace("/", "_").replace("[", "_").replace("]", "_")
    target_dir = os.path.join(test_dir, ".temp", nodeid)
    os.makedirs(target_dir, exist_ok=True)
    cocotb_test.simulator.run(
        python_search=[tests_dir],
        verilog_sources=[os.path.join(hdl_dir, f) for f in SOURCES],
        toplevel="pe_wght_unit",
        module="pe_wght_unit_tb",
        sim_build=target_dir,
        testcase="test_random",
        parameters={"WGHT_SPARSITY_EN": sparse, "PARALLEL_MACS": 2, "WGHT_DATA_ADDR": 192, "WGHT_ADDR_ADDR": 64,
                    "PSUM_ADDR": 32},
        force_compile=True,
        simulator="icarus",
        extra_env={"SEED": str(seed), "PASSES": "50"},
    )
