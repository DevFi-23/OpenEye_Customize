# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""run_round_relu.py <tag> <checkpoint> [image]: a models/train_cifar.py checkpoint on the RTL as test_real_vgg16_narrow
runs it, through round_relu_tb.py (ReLU layers with act_round); OPENEYE_SIM / WGHT_SPARSITY_EN from the environment.
Output test/.temp/round_relu_<tag>/ (cocotb_sim.log, profile.json). From the repository root:
  OPENEYE_SIM=verilator venv/bin/python doc/experiments/2026-12-10_sparsity_sweep/run_round_relu.py a85 \\
      doc/demo_notebooks/vgg16_narrow_sparsity/a85_ft.pth"""
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, *[os.pardir] * 3))
sys.path.insert(0, os.path.join(REPO, "test", "cocotb_fpga"))
os.chdir(os.path.join(REPO, "test", "cocotb_fpga"))
import cocotb_test.simulator  # noqa: E402
import test_conv_const as conv  # noqa: E402

tag, checkpoint = sys.argv[1], os.path.abspath(os.path.join(REPO, sys.argv[2]))
image = sys.argv[3] if len(sys.argv) > 3 else "0"
real = cocotb_test.simulator.run


def run(**kw):
    kw["module"] = "round_relu_tb"
    kw["testcase"] = "round_test"
    kw["python_search"] = list(kw.get("python_search", [])) + [HERE]
    kw["extra_env"] = dict(kw["extra_env"], USE_RANDOM_VALUES="0", OPENEYE_MODEL_WEIGHTS=checkpoint,
                           OPENEYE_INPUT_IMAGE=image, OPENEYE_FAIL_ON_STALL="2000000", OPENEYE_PROFILE="1")
    return real(**kw)


cocotb_test.simulator.run = run
request = types.SimpleNamespace(node=types.SimpleNamespace(nodeid=f"round_relu_{tag}"))
verdict = "PASS"
try:
    conv._run_conv_const("VGG16_NARROW", 8, 2, num_glb_iact=1, input_channels=3, request=request, input_height=32,
                         quant_amount=64, dma_bitwidth=64, random_data=True, expect_layers=17)
except BaseException as e:  # noqa: BLE001 - the verdict is the result
    verdict = f"FAIL ({type(e).__name__}: {e})"
print(f"RESULT {tag}: {verdict}", flush=True)
