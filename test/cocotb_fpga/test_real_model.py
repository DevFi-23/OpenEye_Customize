# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""The trained PyTorch MNIST model through the toolchain's own path on the RTL.

OpenEye_FPGA_tb with USE_RANDOM_VALUES=0 builds models/mnist_conv_net.SimpleMNISTConvNet; OPENEYE_MODEL_WEIGHTS loads the
trained checkpoint doc/demo_notebooks/mnist_unquantized_model.pth, which onnx2model quantizes statically (calibration
on MNIST training images, zero point 0, one weight scale per layer); OPENEYE_INPUT_IMAGE feeds MNIST test image <i>,
preprocessed as in training. LayerParameters, DRAMContents and the mappers then carry the model's int8 weights, int32
biases, quantizer multipliers and ReLU bounds to the RTL, which runs Conv 32, MaxPool, Conv 64, MaxPool, Conv 64,
Dense 3136 -> 10 on chip. The testbench checks the iact buffer after every layer and the final psums against its
reference; test/test_onnx_model_flow.py checks that reference against ONNX Runtime (rounding differences only).

Both images run through the whole model bit-exact (every buffer check and the Dense psums) and the DUT gives their
class (7 and 2). Image 0 has an empty pass in conv3 (in the window of the last output line the channels 44..47 are all
zero), which stopped the rest of the layer before bug #31 was fixed in PE.v (doc/experiments/2026-10-30_bug31_fix.md);
image 1 needed the fix of bug #32 (conv3 computes two filters at a time and got the biases of the filter pairs swapped).

test_real_model_activation runs the variants with Leaky ReLU, SiLU and hard-swish (models/train_mnist.py, checkpoints
doc/demo_notebooks/mnist_<activation>_model.pth, skipped when missing) the same way: the activation hardware
(doc/experiments/2026-11-02_activation_rtl_design.md) computes them, Leaky ReLU as a second slope, SiLU and hard-swish
as a 256-entry table loaded per layer, all rounded to nearest; every buffer check and the Dense psums bit-exact.

test_real_vgg16_narrow runs the CIFAR-10 VGG16-narrow of models/train_cifar.py (checkpoint
doc/demo_notebooks/cifar10_vgg16_narrow_model.pth, skipped when missing; models/cifar_vgg.py: 13 Conv 3 x 3 with 32 / 64
filters and ReLU, MaxPool at 32, 16 and 8 pixels, Dense 1024 -> 10, batch normalization folded) the same way:
models/trained_models.load_trained picks the network and CIFAR-10 for the calibration and OPENEYE_INPUT_IMAGE (3 input
channels, padded to 4 by open_eye.channel_pad), 17 layers on chip (doc/experiments/2026-12-08_vgg16_narrow.md).

Usage (from the repository root; about 11 minutes per MNIST image on Icarus; VGG16-narrow about 5.5 minutes per image on
Verilator, 40 on Icarus, where it is skipped unless OPENEYE_LONG_ICARUS=1):
  venv/bin/python -m pytest -q test/cocotb_fpga/test_real_model.py
  OPENEYE_SIM=verilator venv/bin/python -m pytest -q test/cocotb_fpga/test_real_model.py -k vgg16
"""
import os

import pytest

import sim_backend
import test_conv_const as conv
from open_eye import open_eye_dir

DEMO = os.path.abspath(os.path.join(open_eye_dir, os.pardir, os.pardir, "doc", "demo_notebooks"))
CHECKPOINT = os.path.join(DEMO, "mnist_unquantized_model.pth")
VGG16_NARROW = os.path.join(DEMO, "cifar10_vgg16_narrow_model.pth")


def run_trained(checkpoint, image, request, monkeypatch, layer="MNIST_REAL", input_channels=1, input_height=28,
                expect_layers=6, fail_on_stall="400000"):
    """The trained checkpoint on the RTL with test image <image> of its dataset. layer only names the run (the
    testbench builds the network from the checkpoint); input_channels / input_height describe the input."""
    if not os.path.exists(checkpoint):
        pytest.skip(f"trained checkpoint {checkpoint} not available")
    real_run = conv.cocotb_test.simulator.run

    def run(**kw):
        kw["extra_env"] = dict(kw["extra_env"], USE_RANDOM_VALUES="0", OPENEYE_MODEL_WEIGHTS=checkpoint,
                               OPENEYE_INPUT_IMAGE=str(image), OPENEYE_FAIL_ON_STALL=fail_on_stall)
        return real_run(**kw)
    monkeypatch.setattr(conv.cocotb_test.simulator, "run", run)
    conv._run_conv_const(layer, 8, 2, num_glb_iact=1, input_channels=input_channels, request=request,
                         input_height=input_height, quant_amount=64, dma_bitwidth=64, random_data=True,
                         expect_layers=expect_layers)


@pytest.mark.parametrize("image", [0, 1])
def test_real_model(image, request, monkeypatch):
    run_trained(CHECKPOINT, image, request, monkeypatch)


@pytest.mark.parametrize("image", [0, 1])
@pytest.mark.parametrize("activation", ["leaky_relu", "silu", "hardswish"])
def test_real_model_activation(activation, image, request, monkeypatch):
    run_trained(os.path.join(DEMO, f"mnist_{activation}_model.pth"), image, request, monkeypatch)


@pytest.mark.parametrize("image", [0, 1])
def test_real_vgg16_narrow(image, request, monkeypatch):
    # About 930,000 cycles: 5.5 minutes per image on Verilator, 40 on Icarus (kept out of the Icarus regression)
    if sim_backend.selected() == "icarus" and os.environ.get("OPENEYE_LONG_ICARUS") != "1":
        pytest.skip("VGG16-narrow runs with OPENEYE_SIM=verilator (on Icarus only with OPENEYE_LONG_ICARUS=1)")
    # The 32 x 32 convolutions compute for a few 100,000 cycles in one main FSM state
    # OPENEYE_VGG16_CHECKPOINT=<file .pth>: another checkpoint of models/train_cifar.py, e.g. a sparse variant
    # (doc/experiments/2026-12-10_sparsity_sweep.md); run it with its own OPENEYE_RUN_TAG
    checkpoint = os.path.abspath(os.environ.get("OPENEYE_VGG16_CHECKPOINT") or VGG16_NARROW)   # the sim has its own cwd
    run_trained(checkpoint, image, request, monkeypatch, layer="VGG16_NARROW", input_channels=3, input_height=32,
                expect_layers=17, fail_on_stall="2000000")
