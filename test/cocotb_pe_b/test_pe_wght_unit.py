# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Runner of the hdl/pe_wght_unit.v testbench (pe_wght_unit_tb.py), step S2.3 of the sparsity split
(doc/experiments/2026-12-01_s2_3_pe_wght_unit.md). Icarus.

  WGHT_SPARSITY_EN 1 (CSC, and raw passes) and 0 (dense), PARALLEL_MACS 2 (the encoder's), the FPGA SPad sizes
  (WGHT_DATA_ADDR 192, WGHT_ADDR_ADDR 64, PSUM_ADDR 32); 4 seeds of 50 random passes each. test_two_banks: the same with
  PASS_OVERLAP = 2 (stage PA2 of P2, doc/experiments/2026-12-23_p2_design.md), where most passes are written while the
  previous one is read, and some keep the weights of the previous one; 6 seeds of 100. No test may see an RTL $error.
Usage: venv/bin/python -m pytest -q test/cocotb_pe_b/test_pe_wght_unit.py"""
import logging
import os
import sys

import pytest
import cocotb_test.simulator

from open_eye import hdl_dir, test_dir

tests_dir = os.path.abspath(os.path.dirname(__file__))
sys.path[:0] = [tests_dir, test_dir]

from rtl_messages import assert_no_rtl_messages     # noqa: E402

SOURCES = ["pe_wght_unit.v", "data_pipeline_wght.v", "SPad_SP.v", "RAM_SP.v", "RAM_SP_generic.v", "SPad_DP.v", "RAM_DP.v",
           "RAM_DP_generic.v"]


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
@pytest.mark.parametrize("sparse", [1, 0])
def test_random_passes(sparse, seed, request, caplog):
    _run(sparse, seed, request, caplog, 0, 50)


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
@pytest.mark.parametrize("sparse", [1, 0])
def test_two_banks(sparse, seed, request, caplog):
    _run(sparse, seed, request, caplog, 2, 100)


def _run(sparse, seed, request, caplog, overlap, passes):
    nodeid = request.node.nodeid.replace("::", "_").replace("/", "_").replace("[", "_").replace("]", "_")
    target_dir = os.path.join(test_dir, ".temp", nodeid)
    os.makedirs(target_dir, exist_ok=True)
    caplog.set_level(logging.INFO)
    cocotb_test.simulator.run(
        python_search=[tests_dir],
        verilog_sources=[os.path.join(hdl_dir, f) for f in SOURCES],
        toplevel="pe_wght_unit",
        module="pe_wght_unit_tb",
        sim_build=target_dir,
        testcase="test_random",
        parameters={"WGHT_SPARSITY_EN": sparse, "PARALLEL_MACS": 2, "WGHT_DATA_ADDR": 192, "WGHT_ADDR_ADDR": 64,
                    "PSUM_ADDR": 32, "PASS_OVERLAP": overlap},
        force_compile=True,
        simulator="icarus",
        extra_env={"SEED": str(seed), "PASSES": str(passes)},
    )
    assert_no_rtl_messages(caplog)
