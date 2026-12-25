# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Runner of the hdl/pass_sequencer.v testbench (pass_sequencer_tb.py). Icarus, a second per case.
Usage: venv/bin/python -m pytest -q test/cocotb_pass_sequencer/test_pass_sequencer.py"""
import logging
import os
import sys

import pytest
import cocotb_test.simulator

from open_eye import hdl_dir, test_dir

tests_dir = os.path.abspath(os.path.dirname(__file__))
sys.path.insert(0, test_dir)

from rtl_messages import assert_no_rtl_messages     # noqa: E402


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
def test_pass_sequencer(seed, request, caplog):
    caplog.set_level(logging.INFO)
    nodeid = request.node.nodeid.replace("::", "_").replace("/", "_").replace("[", "_").replace("]", "_")
    target_dir = os.path.join(test_dir, ".temp", nodeid)
    os.makedirs(target_dir, exist_ok=True)
    cocotb_test.simulator.run(
        python_search=[tests_dir],
        verilog_sources=[os.path.join(hdl_dir, "pass_sequencer.v")],
        toplevel="pass_sequencer",
        module="pass_sequencer_tb",
        sim_build=target_dir,
        testcase="test_random_layers",
        parameters={"YCLS_WIDTH": 2},
        force_compile=True,
        simulator="icarus",
        extra_env={"SEED": str(seed), "LAYERS": "60"},
    )
    assert_no_rtl_messages(caplog)
