"""run_bubbles.py <suite> <case> <mode> <out_dir>: one case of step S2.0 through bubble_probe.py, on Icarus.

  suite  conv   test_profile.py::test_profile_conv[<case>]   (6 + 3 cases of doc/perf/baseline_2026-11-18)
         model  test_profile.py::test_profile_model[<case>]  (3 whole models of the same baseline)
         paper  test_profile.py::test_profile_paper[<case>]  (Table 3, doc/perf/paper_table3_2026-11-18[_dense])
         relu   test_paper_relu.py of 2026-11-17_paper_dense_sparse (Table 3 with ReLU, ..._relu_sparse)
  mode   s (SPARSITY_EN=1) or d (SPARSITY_EN=0)

Same arguments and environment as those tests, but under the test id s20_<suite>_<case>_<mode>, so its test/.temp
directory is its own (never shared with the profiler runs, see README_FI "parallel runs share temp dirs"). Copies
bubbles.json and profile.json to <out_dir>/<suite>_<case>_<mode>/ and writes status.txt there. With S20_PROBE=trace_probe
(and S20_TRACE_PE / S20_TRACE_STARTS, see trace_probe.py) it runs the cycle trace instead, under s20t_<...>, and copies
trace.json. From the repository root:
  venv/bin/python doc/experiments/2026-12-01_s2_0_bubbles/run_bubbles.py conv 16x3_f4_q32_dma64 s /tmp/x"""
import os
import shutil
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, *[os.pardir] * 3))
sys.path.insert(0, os.path.join(REPO, "test", "cocotb_fpga"))
os.chdir(os.path.join(REPO, "test", "cocotb_fpga"))
from _pytest.monkeypatch import MonkeyPatch  # noqa: E402
import cocotb_test.simulator  # noqa: E402
import test_conv_const as conv  # noqa: E402
from test_profile import CASES, MODEL_CASES, PAPER_CONFIGS  # noqa: E402

suite, case, mode = sys.argv[1:4]
out_dir = os.path.abspath(os.path.join(REPO, sys.argv[4])) if not os.path.isabs(sys.argv[4]) else sys.argv[4]
assert mode in ("s", "d"), mode
name = f"{suite}_{case}_{mode}"
probe = os.environ.get("S20_PROBE", "bubble_probe")         # trace_probe: cycle trace of chosen passes
prefix = "s20_" if probe == "bubble_probe" else "s20t_"
for var in ("OPENEYE_ACTIVATION", "OPENEYE_WGHT_ZERO_FRACTION", "OPENEYE_WGHT_LAYOUT", "OPENEYE_FORCE_RAW_WGHT",
            "OPENEYE_IACT_ZERO_FRACTION", "IACT_SPARSITY_EN", "WGHT_SPARSITY_EN", "OPENEYE_SIM", "P_LAYER"):
    os.environ.pop(var, None)
env = {"SPARSITY_EN": "1" if mode == "s" else "0", "OPENEYE_PROFILE": "1"}
if suite != "conv":
    env.update(OPENEYE_SEED="1", OPENEYE_FAIL_ON_STALL="400000")
if suite in ("paper", "relu"):
    env["OPENEYE_KEEP_GOING"] = "1"
os.environ.update(env)
real = cocotb_test.simulator.run


def run(**kw):
    kw["module"] = probe
    kw["testcase"] = "probe_test"
    kw["python_search"] = list(kw.get("python_search", [])) + [HERE]
    kw["extra_env"] = dict(kw["extra_env"], **env)
    return real(**kw)


cocotb_test.simulator.run = run
mp = MonkeyPatch()
request = types.SimpleNamespace(node=types.SimpleNamespace(nodeid=f"{prefix}{name}"))
verdict = "PASS"
try:
    if suite == "conv":
        width, height, channels, filters, quant_amount, dma_bitwidth = CASES[case]
        mp.setattr(conv, "INPUT_SIZE_X", width)
        mp.setattr(conv, "NUM_FILTERS", filters)
        conv._run_conv_const("Convolution_Single", 8, 2, num_glb_iact=1, input_channels=channels, request=request,
                             input_height=height, ramp_iacts=True, asymmetric_kernel=True,
                             quant_amount=quant_amount, dma_bitwidth=dma_bitwidth)
    elif suite == "model":
        layer, channels, quant_amount = MODEL_CASES[case]
        conv._run_conv_const(layer, 8, 2, num_glb_iact=1, input_channels=channels, request=request,
                             input_height=28, quant_amount=quant_amount, dma_bitwidth=64, random_data=True,
                             expect_layers=6)
    elif suite in ("paper", "relu"):
        cluster_rows, pes_x, pes_y = PAPER_CONFIGS[case]
        mp.setattr(conv, "NUM_GLB_PSUM", pes_x)
        mp.setattr(conv, "NUM_GLB_WGHT", pes_y)
        conv._run_conv_const("PAPER_MNIST" if suite == "paper" else "PAPER_MNIST_RELU", 8, cluster_rows,
                             num_glb_iact=1, input_channels=1, request=request, input_height=28, quant_amount=32,
                             dma_bitwidth=64, random_data=True, expect_layers=7)
    else:
        raise ValueError(suite)
except BaseException as e:      # noqa: BLE001 (report and keep the files of a failed case)
    verdict = f"FAIL ({type(e).__name__}: {str(e).splitlines()[0] if str(e) else ''})"
finally:
    mp.undo()
    sim_dir = os.path.join(REPO, "test", ".temp", f"{prefix}{name}")
    dest = os.path.join(out_dir, name)
    os.makedirs(dest, exist_ok=True)
    for f in ("bubbles.json", "trace.json", "profile.json"):
        if os.path.exists(os.path.join(sim_dir, f)):
            shutil.copy2(os.path.join(sim_dir, f), os.path.join(dest, f))
    with open(os.path.join(dest, "status.txt"), "w") as f:
        f.write(verdict + "\n")
print(f"RESULT {name}: {verdict}", flush=True)
