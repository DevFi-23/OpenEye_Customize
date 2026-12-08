# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""run_neg.py <name> <mode> [<bank> <cycle>]: the Dense layer of test_dense_ten_outputs[1-1] (K 32 -> 10, 2 cluster
rows, 1 column, 3 iact banks, OPENEYE_SEED 1: the probe ten_1_1 of doc/experiments/2026-12-07_v3_dense, whose trace
gives the write cycles) through neg_fc.py, Icarus. Log: test/.temp/fcneg_<name>/cocotb_sim.log (the NEG lines of
the forcer, the "FC activation RAM check" line, the result check).
From the repository root:  venv/bin/python doc/experiments/2026-12-07_d1_fc_check/run_neg.py last force 0 811"""
import os
import sys
import types

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 3))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(REPO, "test", "cocotb_fpga"))
os.chdir(os.path.join(REPO, "test", "cocotb_fpga"))
import cocotb_test.simulator  # noqa: E402
import test_gemm_layer as gemm  # noqa: E402

name, mode = sys.argv[1], sys.argv[2]
bank, cycle = (sys.argv[3], sys.argv[4]) if len(sys.argv) > 4 else ("0", "0")
orig_run = cocotb_test.simulator.run


def run(**kw):
    kw.setdefault("extra_env", {}).update({"NEG_MODE": mode, "NEG_BANK": bank, "NEG_CYCLE": cycle,
                                          "OPENEYE_SEED": "1", "OPENEYE_PROBE_FSM": "1",
                                          "OPENEYE_FAIL_ON_STALL": "5000"})
    kw["module"] = "neg_fc"
    kw["testcase"] = "neg_test"
    kw["python_search"] = list(kw.get("python_search", [])) + [HERE]
    return orig_run(**kw)


cocotb_test.simulator.run = run
for key in ("OPENEYE_SKIP_FC_WRITE_CHECK", "OPENEYE_CHECK_FC_WRITES", "OPENEYE_SIM"):
    os.environ.pop(key, None)
request = types.SimpleNamespace(node=types.SimpleNamespace(nodeid=f"fcneg_{name}"))
verdict = "PASS"
try:
    gemm.test_gemm_layer(INPUT_SIZE=32, OUTPUT_SIZE=10, CLUSTER_ROWS=2, NUM_GLB_IACT=3, NUM_GLB_PSUM=4,
                         NUM_GLB_WGHT=3, DATAFLOW="row_stationary", request=request, PARALLEL_MACS=1,
                         CLUSTER_COLUMNS=1)
except BaseException as e:  # noqa: BLE001
    verdict = f"FAIL ({type(e).__name__})"
print(f"RESULT {name} ({mode} bank {bank} cycle {cycle}): {verdict}")
