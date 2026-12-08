# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""pad_node.py <pytest node id> ...: run testbench tests with the padding scrambler of pad_fc.py (random activations
at every position past the end of a Dense layer's input in the converter RAMs), Icarus. Sim directories get the tag
_fcpad (test_gemm_layer ignores the tag: do not run the same gemm test at the same time). The test passes only if
every output is bit-exact. From the repository root:
  venv/bin/python doc/experiments/2026-12-07_d1_fc_check/pad_node.py "test_dense_chain.py::test_dense_chain[mlp_cr4]"
"""
import os
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 3))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(REPO, "test", "cocotb_fpga"))
os.chdir(os.path.join(REPO, "test", "cocotb_fpga"))
import cocotb_test.simulator  # noqa: E402
import pytest  # noqa: E402

orig_run = cocotb_test.simulator.run


def run(**kw):
    kw.setdefault("extra_env", {})["PAD_SEED"] = os.environ.get("PAD_SEED", "7")
    for key in ("OPENEYE_SKIP_FC_WRITE_CHECK", "OPENEYE_CHECK_FC_WRITES", "OPENEYE_SIM"):
        os.environ.pop(key, None)
    kw["module"] = "pad_fc"
    kw["testcase"] = "pad_test"
    kw["python_search"] = list(kw.get("python_search", [])) + [HERE]
    return orig_run(**kw)


cocotb_test.simulator.run = run
os.environ["OPENEYE_RUN_TAG"] = "_fcpad"
sys.exit(pytest.main(["-q", "-p", "no:cacheprovider"] + sys.argv[1:]))
