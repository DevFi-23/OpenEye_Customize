"""run_v1.py <name> <layer mode> <width> <height> <channels> <filters> [output size]: one model through the unmodified
testbench (test_conv_const._run_conv_const: MNIST platform CR 2 x CC 2, NUM_GLB_IACT 1, random data, seed 1) for step
V1 of doc/experiments/2026-12-06_vgg16_blockers.md (CHANNEL_CYCLE_WIDTH, IACT_BUFFER_ADDR_WIDTH, pack_registers guard).
The build parameters come from the environment (CHANNEL_CYCLE_WIDTH, IACT_BUFFER_ADDR_WIDTH, OPENEYE_SIM=verilator ...).
Log: test/.temp/v1_<name>/cocotb_sim.log. From the repository root:
  OPENEYE_SIM=verilator venv/bin/python doc/experiments/2026-12-06_v1_widths/run_v1.py c256 Convolution_Single 8 4 256 4
"""
import os
import sys
import types

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 3))
sys.path.insert(0, os.path.join(REPO, "test", "cocotb_fpga"))
os.chdir(os.path.join(REPO, "test", "cocotb_fpga"))
import sim_backend  # noqa: E402  (OPENEYE_SIM, as conftest.py does for pytest)
sim_backend.install()
import test_conv_const as conv  # noqa: E402

name, mode = sys.argv[1], sys.argv[2]
width, height, channels, filters = (int(v) for v in sys.argv[3:7])
output_size = int(sys.argv[7]) if len(sys.argv) > 7 else 1
layers = {"Convolution_Single": 1, "Conv_Pool_Conv": 3, "Conv_Pool_Conv_Out": 3, "Convolution_Stack": 2}[mode]
os.environ["OPENEYE_SEED"] = "1"
os.environ["OPENEYE_PROFILE"] = "1"
os.environ["OUTPUT_SIZE"] = str(output_size)
os.environ.setdefault("OPENEYE_FAIL_ON_STALL", "200000")
conv.INPUT_SIZE_X = width
conv.NUM_FILTERS = filters
conv.NUM_GLB_PSUM = 4
request = types.SimpleNamespace(node=types.SimpleNamespace(nodeid=f"v1_{name}"))
verdict = "PASS"
try:
    conv._run_conv_const(mode, 8, 2, num_glb_iact=1, input_channels=channels, request=request, input_height=height,
                         random_data=True, expect_layers=layers)
except BaseException as exc:  # noqa: BLE001 - report every failure kind (assert, guard, simulator)
    verdict = f"FAIL {type(exc).__name__}: {str(exc).splitlines()[0][:200] if str(exc) else ''}"
build = ", ".join(f"{k}={os.environ[k]}" for k in ("CHANNEL_CYCLE_WIDTH", "IACT_BUFFER_ADDR_WIDTH", "OPENEYE_SIM")
                  if k in os.environ)
print(f"RESULT v1_{name} {mode} {width}x{height}x{channels} -> {filters} (out {output_size}) [{build}]: {verdict}")
