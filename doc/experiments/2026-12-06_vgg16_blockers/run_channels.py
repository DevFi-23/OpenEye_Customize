"""run_channels.py <name> <channels> [filters] [width] [height]: one Convolution_Single layer with many input channels
through the unmodified testbench (default build, Icarus, random data, seed 1), to test the 5-bit channel-batch counter
of OpenEye_FPGA.v (iact_channels_counter, reg [4:0]) against iact_channel_max_cycles = channels / 4: 128 channels give
32 (the counter reaches 31: fits), 256 give 64 (the counter wraps at 32 and never meets 63).
Log: test/.temp/ch_<name>/cocotb_sim.log. From the repository root:
  venv/bin/python doc/experiments/2026-12-06_vgg16_blockers/run_channels.py c128 128
"""
import os
import sys
import types

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 3))
sys.path.insert(0, os.path.join(REPO, "test", "cocotb_fpga"))
os.chdir(os.path.join(REPO, "test", "cocotb_fpga"))
import test_conv_const as conv  # noqa: E402

name, channels = sys.argv[1], int(sys.argv[2])
filters = int(sys.argv[3]) if len(sys.argv) > 3 else 4
width = int(sys.argv[4]) if len(sys.argv) > 4 else 8
height = int(sys.argv[5]) if len(sys.argv) > 5 else 4
os.environ["OPENEYE_SEED"] = "1"
os.environ["OPENEYE_PROFILE"] = "1"
os.environ.setdefault("OPENEYE_FAIL_ON_STALL", "200000")
conv.INPUT_SIZE_X = width
conv.NUM_FILTERS = filters
conv.NUM_GLB_PSUM = 4
request = types.SimpleNamespace(node=types.SimpleNamespace(nodeid=f"ch_{name}"))
verdict = "PASS"
try:
    conv._run_conv_const("Convolution_Single", 8, 2, num_glb_iact=1, input_channels=channels, request=request,
                         input_height=height, random_data=True, expect_layers=1)
except BaseException as exc:  # noqa: BLE001 - report every failure kind (assert, guard, simulator)
    verdict = f"FAIL {type(exc).__name__}: {str(exc).splitlines()[0][:200] if str(exc) else ''}"
print(f"RESULT ch_{name} channels={channels} filters={filters} {width}x{height}: {verdict}")
