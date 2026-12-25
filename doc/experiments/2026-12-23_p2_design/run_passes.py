# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""run_passes.py <tag> <checkpoint> <image> <layer>: one layer of the trained VGG16-narrow through probe_passes.py on
Icarus (a copy of doc/experiments/2026-12-10_fsm_overlap/run_probe.py with another probe module). Output
test/.temp/p2_passes_<tag>/passes.json. Called by run_passes.sh."""
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, *[os.pardir] * 3))
sys.path.insert(0, os.path.join(REPO, "test", "cocotb_fpga"))
os.chdir(os.path.join(REPO, "test", "cocotb_fpga"))
import cocotb_test.simulator  # noqa: E402
import test_conv_const as conv  # noqa: E402

tag = sys.argv[1]
checkpoint = os.path.abspath(os.path.join(REPO, sys.argv[2] if len(sys.argv) > 2 else
                                          "doc/demo_notebooks/cifar10_vgg16_narrow_model.pth"))
image = sys.argv[3] if len(sys.argv) > 3 else "0"
layer_only = sys.argv[4] if len(sys.argv) > 4 else None
real = cocotb_test.simulator.run


def run(**kw):
    kw["module"] = "probe_passes"
    kw["testcase"] = "probe_test"
    kw["python_search"] = list(kw.get("python_search", [])) + [HERE]
    env = dict(kw["extra_env"], USE_RANDOM_VALUES="0", OPENEYE_MODEL_WEIGHTS=checkpoint, OPENEYE_INPUT_IMAGE=image,
               OPENEYE_FAIL_ON_STALL="2000000", OPENEYE_PROFILE="1")
    if layer_only is not None:
        env["OPENEYE_LAYER_ONLY"] = layer_only
    kw["extra_env"] = env
    return real(**kw)


cocotb_test.simulator.run = run
request = types.SimpleNamespace(node=types.SimpleNamespace(nodeid=f"p2_passes_{tag}"))
verdict = "PASS"
try:
    conv._run_conv_const("VGG16_NARROW", 8, 2, num_glb_iact=1, input_channels=3, request=request, input_height=32,
                         quant_amount=64, dma_bitwidth=64, random_data=True, expect_layers=17)
except BaseException as e:  # noqa: BLE001 - the verdict is the result
    verdict = f"FAIL ({type(e).__name__}: {e})"
print(f"RESULT {tag}: {verdict}", flush=True)
