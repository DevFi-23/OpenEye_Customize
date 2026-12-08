# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""run_fc.py <name> [KEY=VALUE ...]: one Dense layer of test_gemm_layer through probe_fc (converter RAM trace), the
unmodified OpenEye_FPGA_tb, Icarus. Options (defaults = test_dense_ten_outputs[1-1]): K (32), N (10), CR (2),
IACT (NUM_GLB_IACT, 3), GLBP (4), WGHT (3), CC (CLUSTER_COLUMNS, 1), PM (PARALLEL_MACS, 1), DF (row_stationary),
SEED (1). Trace: test/.temp/fcprobe_<name>/fc_trace.jsonl, log: test/.temp/fcprobe_<name>/cocotb_sim.log.
From the repository root:  venv/bin/python doc/experiments/2026-12-07_v3_dense/run_fc.py ten_1_1"""
import os
import sys
import types

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 3))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(REPO, "test", "cocotb_fpga"))
os.chdir(os.path.join(REPO, "test", "cocotb_fpga"))
import cocotb_test.simulator  # noqa: E402
import test_gemm_layer as gemm  # noqa: E402

name = sys.argv[1]
opt = dict(a.split("=", 1) for a in sys.argv[2:])
trace = os.path.join(REPO, "test", ".temp", f"fcprobe_{name}", "fc_trace.jsonl")
orig_run = cocotb_test.simulator.run


def run(**kw):
    env = kw.setdefault("extra_env", {})
    env.update({"FC_TRACE": trace, "OPENEYE_CHECK_FC_WRITES": "1", "OPENEYE_SEED": opt.get("SEED", "1"),
                "OPENEYE_PROBE_FSM": "1", "OPENEYE_FAIL_ON_STALL": "5000"})
    kw["module"] = "probe_fc"
    kw["testcase"] = "probe_test"
    kw["python_search"] = list(kw.get("python_search", [])) + [HERE]
    return orig_run(**kw)


cocotb_test.simulator.run = run
os.environ.pop("OPENEYE_SKIP_FC_WRITE_CHECK", None)
request = types.SimpleNamespace(node=types.SimpleNamespace(nodeid=f"fcprobe_{name}"))
verdict = "PASS"
try:
    gemm.test_gemm_layer(INPUT_SIZE=int(opt.get("K", 32)), OUTPUT_SIZE=int(opt.get("N", 10)),
                         CLUSTER_ROWS=int(opt.get("CR", 2)), NUM_GLB_IACT=int(opt.get("IACT", 3)),
                         NUM_GLB_PSUM=int(opt.get("GLBP", 4)), NUM_GLB_WGHT=int(opt.get("WGHT", 3)),
                         DATAFLOW=opt.get("DF", "row_stationary"), request=request,
                         PARALLEL_MACS=int(opt.get("PM", 1)), CLUSTER_COLUMNS=int(opt.get("CC", 1)))
except BaseException as e:  # noqa: BLE001
    verdict = f"FAIL ({type(e).__name__})"
print(f"RESULT {name}: {verdict}; trace {trace}")
