# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Runner of the side-by-side test of PE.v and pe_b (tb_pe_equiv.v, pe_equiv_tb.py), step S2.4 of the sparsity split
(doc/experiments/2026-12-01_s2_4_pe_b.md). Icarus.

  SPARSITY_EN 1 (TRANS_BITWIDTH_IACT 24) and 0 (16); seeds 1-6 of 12 layers each.
Usage: venv/bin/python -m pytest -q test/cocotb_pe_b/test_pe_equiv.py"""
import os
import sys

import pytest
import cocotb_test.simulator

from open_eye import hdl_dir, test_dir

tests_dir = os.path.abspath(os.path.dirname(__file__))
sys.path.insert(0, tests_dir)

PE_SOURCES = ["PE.v", "pe_b.v", "pe_ctrl.v", "pe_iact_unit.v", "pe_wght_unit.v", "pe_mac_unit.v", "mux_iact.v",
              "data_pipeline_iact.v", "data_pipeline_wght.v", "SPad_SP.v", "RAM_SP.v", "RAM_SP_generic.v", "SPad_DP.v",
              "RAM_DP.v", "RAM_DP_generic.v", "SPad_DP_RW.v", "RAM_DP_RW.v", "RAM_DP_RW_generic.v", "multiplier.v",
              "adder.v", "adder_tree.v", "dsp_unit.v", "mux2.v"]


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
@pytest.mark.parametrize("sparse", [1, 0])
def test_equiv(sparse, seed, request):
    nodeid = request.node.nodeid.replace("::", "_").replace("/", "_").replace("[", "_").replace("]", "_")
    target_dir = os.path.join(test_dir, ".temp", nodeid)
    os.makedirs(target_dir, exist_ok=True)
    cocotb_test.simulator.run(
        python_search=[tests_dir],
        verilog_sources=[os.path.join(tests_dir, "tb_pe_equiv.v")] + [os.path.join(hdl_dir, f) for f in PE_SOURCES],
        toplevel="tb_pe_equiv",
        module="pe_equiv_tb",
        sim_build=target_dir,
        testcase="test_equiv",
        parameters={"SPARSITY_EN": sparse, "TRANS_BITWIDTH_IACT": 24 if sparse else 16},
        defines={"NO_TRACE": "TRUE", "USE_INTERNAL_PARAMS_PE": "TRUE"},
        force_compile=True,
        simulator="icarus",
        extra_env={"SEED": str(seed), "LAYERS": os.environ.get("LAYERS", "12")},
    )
