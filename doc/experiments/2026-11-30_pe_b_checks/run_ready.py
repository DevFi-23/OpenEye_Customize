"""run_ready.py <tag> <layer> <width> <height> <channels> <filters> [layers] [sparse]: one model through probe_ready.py
(test_conv_const._run_conv_const, CR 2 X 4 Y 3, OPENEYE_SEED=1, profiler on, random data without constant operands).
Output test/.temp/ready_<tag>/ready.json. OPENEYE_IACT_ZERO_FRACTION is passed through. From the repository root:
  venv/bin/python doc/experiments/2026-11-30_pe_b_checks/run_ready.py z40 Convolution_Single 8 4 4 16"""
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, *[os.pardir] * 3))
sys.path.insert(0, os.path.join(REPO, "test", "cocotb_fpga"))
os.chdir(os.path.join(REPO, "test", "cocotb_fpga"))
from _pytest.monkeypatch import MonkeyPatch  # noqa: E402
import cocotb_test.simulator  # noqa: E402
import test_conv_const as conv  # noqa: E402

tag, layer = sys.argv[1], sys.argv[2]
width, height, channels, filters = (int(v) for v in sys.argv[3:7])
layers = int(sys.argv[7]) if len(sys.argv) > 7 else 1
sparse = sys.argv[8] if len(sys.argv) > 8 else "1"
real = cocotb_test.simulator.run


def run(**kw):
    kw["module"] = "probe_ready"
    kw["testcase"] = "probe_test"
    kw["python_search"] = list(kw.get("python_search", [])) + [HERE]
    kw["extra_env"] = dict(kw["extra_env"], OPENEYE_SEED="1", SPARSITY_EN=sparse, OPENEYE_PROFILE="1",
                           OPENEYE_IACT_ZERO_FRACTION=os.environ.get("OPENEYE_IACT_ZERO_FRACTION", "0"))
    return real(**kw)


cocotb_test.simulator.run = run
mp = MonkeyPatch()
mp.setattr(conv, "NUM_GLB_PSUM", 4)
mp.setattr(conv, "NUM_GLB_WGHT", 3)
mp.setattr(conv, "INPUT_SIZE_X", width)
mp.setattr(conv, "NUM_FILTERS", filters)
for name in ("OPENEYE_ACTIVATION", "OPENEYE_WGHT_ZERO_FRACTION", "OPENEYE_WGHT_LAYOUT",
             "OPENEYE_FORCE_RAW_WGHT"):
    os.environ.pop(name, None)
os.environ["SPARSITY_EN"] = sparse
request = types.SimpleNamespace(node=types.SimpleNamespace(nodeid=f"ready_{tag}"))
verdict = "PASS"
try:
    conv._run_conv_const(layer, 8, 2, num_glb_iact=1, input_channels=channels, request=request, input_height=height,
                         quant_amount=32, dma_bitwidth=64, random_data=True, expect_layers=layers)
except BaseException as e:
    verdict = f"FAIL ({type(e).__name__}: {e})"
finally:
    mp.undo()
print(f"RESULT {tag}: {verdict}", flush=True)
