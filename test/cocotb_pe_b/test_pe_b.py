# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Runner of the test of the whole PE pe_b against a Python model (tb_pe_b.v, pe_b_tb.py), step D of the sparsity split
(doc/experiments/2026-12-02_pe_b_default.md); it replaces test_pe_equiv.py of step S2.4 (PE.v removed). Icarus.

  (IACT_SPARSITY_EN, WGHT_SPARSITY_EN) = (1, 1) (TRANS_BITWIDTH_IACT 24), (0, 0) (16), (1, 0) (24, step S3) and
  (0, 1) (16, allowed since 2026-12-05); runtime formats (SPARSITY_RUNTIME_EN = 1, doc/experiments/
  2026-12-05_runtime_sparsity.md) on the (1, 1) build (every layer picks one of the four) and the (1, 0) build;
  seeds 1-6 of 12 layers each (runtime: 24 layers). test_pe_b_overlap: the same with PASS_OVERLAP = 1 (stage PA1 of
  P2, doc/experiments/2026-12-23_p2_design.md), where most layers load the next activations while the PE computes, and
  with PASS_OVERLAP = 2 (stage PA2), where they load the next weights then too. No test may see an RTL $error.
Usage: venv/bin/python -m pytest -q test/cocotb_pe_b/test_pe_b.py"""
import logging
import os
import sys

import pytest
import cocotb_test.simulator

from open_eye import hdl_dir, test_dir

tests_dir = os.path.abspath(os.path.dirname(__file__))
sys.path[:0] = [tests_dir, test_dir]

from rtl_messages import assert_no_rtl_messages     # noqa: E402

PE_SOURCES = ["pe_b.v", "pe_ctrl.v", "pe_iact_unit.v", "pe_wght_unit.v", "pe_mac_unit.v", "mux_iact.v",
              "data_pipeline_iact.v", "data_pipeline_wght.v", "SPad_SP.v", "RAM_SP.v", "RAM_SP_generic.v", "SPad_DP.v",
              "RAM_DP.v", "RAM_DP_generic.v", "SPad_DP_RW.v", "RAM_DP_RW.v", "RAM_DP_RW_generic.v", "multiplier.v",
              "adder.v", "adder_tree.v"]
MODES = [(1, 1, 0), (0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 1), (1, 0, 1)]


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
@pytest.mark.parametrize("mode", MODES, ids=[f"i{i}w{w}" + ("rt" if r else "") for i, w, r in MODES])
def test_pe_b(mode, seed, request, caplog):
    _run(mode, seed, request, caplog, 0)


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
@pytest.mark.parametrize("mode", MODES, ids=[f"i{i}w{w}" + ("rt" if r else "") for i, w, r in MODES])
@pytest.mark.parametrize("overlap", [1, 2])
def test_pe_b_overlap(overlap, mode, seed, request, caplog):
    _run(mode, seed, request, caplog, overlap)


def _run(mode, seed, request, caplog, overlap):
    isp, wsp, runtime = mode
    nodeid = request.node.nodeid.replace("::", "_").replace("/", "_").replace("[", "_").replace("]", "_")
    target_dir = os.path.join(test_dir, ".temp", nodeid)
    os.makedirs(target_dir, exist_ok=True)
    caplog.set_level(logging.INFO)
    cocotb_test.simulator.run(
        python_search=[tests_dir],
        verilog_sources=[os.path.join(tests_dir, "tb_pe_b.v")] + [os.path.join(hdl_dir, f) for f in PE_SOURCES],
        toplevel="tb_pe_b",
        module="pe_b_tb",
        sim_build=target_dir,
        testcase="test_pe_b",
        parameters={"IACT_SPARSITY_EN": isp, "WGHT_SPARSITY_EN": wsp, "TRANS_BITWIDTH_IACT": 24 if isp else 16,
                    "SPARSITY_RUNTIME_EN": runtime, "PASS_OVERLAP": overlap},
        defines={"NO_TRACE": "TRUE", "USE_INTERNAL_PARAMS_PE": "TRUE"},
        force_compile=True,
        simulator="icarus",
        extra_env={"SEED": str(seed), "LAYERS": os.environ.get("LAYERS", "24" if runtime or overlap else "12")},
    )
    assert_no_rtl_messages(caplog)
