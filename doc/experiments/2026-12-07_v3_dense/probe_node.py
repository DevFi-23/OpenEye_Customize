# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""probe_node.py <pytest node id> ...: run any testbench test (test_dense_readout, test_dense_chain, ...) with the
converter RAM recorder of probe_fc.py in place of the live FC write checker, for every Dense layer of the run, Icarus.
The recorder never ends, so the testbench's "FC activation RAM writes incomplete" assertion stops the run after the
last layer has computed (the test "fails"; the trace is complete). Sim directories get the tag _fcprobe; traces:
test/.temp/<node>_fcprobe/fc_trace.jsonl (first Dense layer), fc_trace_1.jsonl (second), ...
From the repository root:
  venv/bin/python doc/experiments/2026-12-07_v3_dense/probe_node.py "test_dense_readout.py::test_dense_readout[k64_n40]"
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
    env = kw.setdefault("extra_env", {})
    env.update({"FC_TRACE": os.path.join(kw["sim_build"], "fc_trace.jsonl"), "OPENEYE_CHECK_FC_WRITES": "1",
                "OPENEYE_FAIL_ON_STALL": "5000"})
    os.environ.pop("OPENEYE_SKIP_FC_WRITE_CHECK", None)
    kw["module"] = "probe_fc"
    kw["testcase"] = "probe_test"
    kw["python_search"] = list(kw.get("python_search", [])) + [HERE]
    return orig_run(**kw)


cocotb_test.simulator.run = run
os.environ["OPENEYE_RUN_TAG"] = "_fcprobe"
sys.exit(pytest.main(["-q", "-p", "no:cacheprovider"] + sys.argv[1:]))
