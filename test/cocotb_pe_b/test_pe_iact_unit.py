# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Runner of the hdl/pe_iact_unit.v testbench (pe_iact_unit_tb.py), step S2.2 of the sparsity split
(doc/experiments/2026-12-01_s2_2_pe_iact_unit.md). Icarus, a few seconds per case.

  sparse: TRANS_BITWIDTH_IACT 24 (PARALLEL_MACS 2 x 12-bit slots, the FPGA build) and 12 (PARALLEL_MACS 1);
  dense:  16 (2 x 8 bits) and 8; 4 seeds of 60 random passes each;
  each with PASS_OVERLAP 0 (one bank) and 1 (two banks, stage PA1 of P2, doc/experiments/2026-12-23_p2_design.md).
Usage: venv/bin/python -m pytest -q test/cocotb_pe_b/test_pe_iact_unit.py"""
import os
import sys

import pytest
import cocotb_test.simulator

from open_eye import hdl_dir, test_dir

tests_dir = os.path.abspath(os.path.dirname(__file__))
sys.path.insert(0, tests_dir)

SOURCES = ["pe_iact_unit.v", "data_pipeline_iact.v", "SPad_SP.v", "RAM_SP.v", "RAM_SP_generic.v", "SPad_DP.v",
           "RAM_DP.v", "RAM_DP_generic.v"]


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
@pytest.mark.parametrize("sparse, trans", [(1, 24), (1, 12), (0, 16), (0, 8)])
def test_random_passes(sparse, trans, seed, request):
    _run(sparse, trans, seed, request, 0)


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
@pytest.mark.parametrize("sparse, trans", [(1, 24), (1, 12), (0, 16), (0, 8)])
def test_two_banks(sparse, trans, seed, request):
    _run(sparse, trans, seed, request, 1)


def _run(sparse, trans, seed, request, overlap):
    nodeid = request.node.nodeid.replace("::", "_").replace("/", "_").replace("[", "_").replace("]", "_")
    target_dir = os.path.join(test_dir, ".temp", nodeid)
    os.makedirs(target_dir, exist_ok=True)
    cocotb_test.simulator.run(
        python_search=[tests_dir],
        verilog_sources=[os.path.join(hdl_dir, f) for f in SOURCES],
        toplevel="pe_iact_unit",
        module="pe_iact_unit_tb",
        sim_build=target_dir,
        testcase="test_random",
        parameters={"IACT_SPARSITY_EN": sparse, "TRANS_BITWIDTH_IACT": trans, "PASS_OVERLAP": overlap},
        force_compile=True,
        simulator="icarus",
        extra_env={"SEED": str(seed), "PASSES": "60"},
    )
