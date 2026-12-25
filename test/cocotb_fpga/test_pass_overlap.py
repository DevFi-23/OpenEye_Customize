# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Overlapped passes at system level (OpenEye_FPGA parameter PASS_OVERLAP, stage P2 of the N:M0 plan,
doc/experiments/2026-12-23_p2_design.md): the same model on builds with PASS_OVERLAP = 0, 1 and 2. All are checked bit
for bit by the testbench (iact buffer between layers, DMA readout of the last). In addition no RTL block may report an
error (test/rtl_messages.py: the $error checks do not stop an Icarus simulation), and the compute phase of a Conv layer
with several passes must be shorter with overlapped iacts (1), that of an FC layer unchanged. Overlapped weights and the
early start (2) shorten a layer further only where the MACs or the weights, not the 72 cycles of an iact send, take
longest: the layers with 16 and 32 filters. In the 5 x 5 layers a kernel spans two cluster rows: no early start there.

Usage (from the repository root, two minutes per case):
  venv/bin/python -m pytest -q test/cocotb_fpga/test_pass_overlap.py
"""
import json
import logging
import os
import sys

import pytest

from open_eye import test_dir
import test_conv_const as conv

sys.path.insert(0, test_dir)

from rtl_messages import assert_no_rtl_messages     # noqa: E402

# id: (LAYER, layers, width, height, input channels, filters, kernel, environment, layers shorter with 1 than with 0,
#      layers shorter with 2 than with 1)
CASES = {
    "c4_f4":            ("Convolution_Single", 1, 8, 8, 4, 4, 3, {}, [0], []),
    "c8_f8":            ("Convolution_Single", 1, 8, 4, 8, 8, 3, {}, [0], []),          # weights sent for every pass
    "c8_f8_wz50":       ("Convolution_Single", 1, 8, 4, 8, 8, 3, {"OPENEYE_WGHT_ZERO_FRACTION": "0.5"}, [0], []),
    "c8_f8_z95":        ("Convolution_Single", 1, 8, 4, 8, 8, 3, {"OPENEYE_IACT_ZERO_FRACTION": "0.95"}, [0], []),
    "empty_first":      ("Convolution_Single", 1, 8, 4, 4, 4, 3, {"OPENEYE_ZERO_BLOCK": "y:0:2"}, [0], []),
    "empty_middle":     ("Convolution_Single", 1, 8, 8, 4, 4, 3, {"OPENEYE_ZERO_BLOCK": "y:3:6"}, [0], []),
    "dense_formats":    ("Convolution_Single", 1, 8, 4, 8, 8, 3, {"SPARSITY_EN": "0"}, [0], []),
    "conv_pool_conv":   ("Conv_Pool_Conv", 3, 8, 4, 2, 8, 3, {}, [0, 2], [0]),
    "k5_c4_f4":         ("Convolution_Single", 1, 8, 8, 4, 4, 5, {}, [0], []),          # kernel over two cluster rows
    "k5_c8_f8":         ("Convolution_Single", 1, 8, 8, 8, 8, 5, {}, [0], []),
    "k5_c8_f16":        ("Convolution_Single", 1, 8, 8, 8, 16, 5, {}, [0], [0]),
    "c4_f32":           ("Convolution_Single", 1, 8, 4, 4, 32, 3, {}, [0], [0]),
    "c8_f16":           ("Convolution_Single", 1, 8, 4, 8, 16, 3, {}, [0], [0]),
    "c8_f32_wz50":      ("Convolution_Single", 1, 8, 4, 8, 32, 3, {"OPENEYE_WGHT_ZERO_FRACTION": "0.5"}, [0], [0]),
    "c8_f32_z95":       ("Convolution_Single", 1, 8, 4, 8, 32, 3, {"OPENEYE_IACT_ZERO_FRACTION": "0.95"}, [0], [0]),
    "c8_f16_dense":     ("Convolution_Single", 1, 8, 4, 8, 16, 3, {"SPARSITY_EN": "0"}, [0], [0]),
    "dense_chain":      ("DENSE_CHAIN_1024_10", 1, 8, 1, 1, 4, 3, {}, [], []),
}
ENVS = ("SPARSITY_EN", "IACT_SPARSITY_EN", "WGHT_SPARSITY_EN", "SPARSITY_RUNTIME_EN", "OPENEYE_LAYER_MODES",
        "OPENEYE_WGHT_ZERO_FRACTION", "OPENEYE_IACT_ZERO_FRACTION", "OPENEYE_ZERO_BLOCK", "OPENEYE_WGHT_BLOCK")


@pytest.mark.parametrize("case", list(CASES))
def test_pass_overlap(case, request, monkeypatch, caplog):
    layer, layers, width, height, channels, filters, kernel, env, shorter, shorter_2 = CASES[case]
    for name in ENVS:
        monkeypatch.delenv(name, raising=False)
    for name, value in dict(env, OPENEYE_SEED="1", OPENEYE_PROFILE="1").items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(conv, "INPUT_SIZE_X", width)
    monkeypatch.setattr(conv, "NUM_FILTERS", filters)
    monkeypatch.setattr(conv, "NUM_GLB_PSUM", 4)
    monkeypatch.setattr(conv, "KERNEL_SIZE_X", kernel)
    monkeypatch.setattr(conv, "KERNEL_SIZE_Y", kernel)
    tag = os.environ.get("OPENEYE_RUN_TAG", "")
    compute = {}
    for overlap in (0, 1, 2):
        monkeypatch.setenv("PASS_OVERLAP", str(overlap))
        monkeypatch.setenv("OPENEYE_RUN_TAG", f"{tag}_po{overlap}")
        run_dir = conv.sim_dir(request.node.nodeid)
        profile = os.path.join(run_dir, "profile.json")
        if os.path.exists(profile):
            os.remove(profile)
        caplog.clear()
        with caplog.at_level(logging.INFO):
            conv._run_conv_const(layer, 8, 2, num_glb_iact=1, input_channels=channels, request=request,
                                 input_height=height, quant_amount=32, dma_bitwidth=64, random_data=True,
                                 expect_layers=layers)
        with open(os.path.join(run_dir, "parameters_FPGA.vh")) as f:
            assert f"parameter PASS_OVERLAP = {overlap}," in f.read()
        assert_no_rtl_messages(caplog)
        with open(profile) as f:
            compute[overlap] = [item["phases"].get("compute", {}).get("cycles", 0) for item in json.load(f)["layers"]]
    print(f"compute cycles per layer, PASS_OVERLAP 0 / 1 / 2: {compute[0]} / {compute[1]} / {compute[2]}")
    for index, cycles in enumerate(zip(compute[0], compute[1], compute[2])):
        text = f"layer {index}: {cycles} compute cycles with PASS_OVERLAP 0, 1, 2"
        assert cycles[0] > cycles[1] if index in shorter else cycles[0] == cycles[1], text
        assert cycles[1] > cycles[2] if index in shorter_2 else cycles[1] == cycles[2], text
