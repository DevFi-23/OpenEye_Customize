# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Per-layer data formats (runtime build, SPARSITY_RUNTIME_EN=1), the (0, 1) build and dense weights with an odd
filter count per PE (bug #48); doc/experiments/2026-12-05_runtime_sparsity.md.

Runtime build: the hardware holds both formats of both operands (IACT_SPARSITY_EN = WGHT_SPARSITY_EN = 1) and every
layer picks its own (OPENEYE_LAYER_MODES, codes "IW", 1 = compressed, 0 = dense, "-" for a pooling layer). A
dense-weight layer is streamed as on a build without weight compression (8-bit weights, 3 DMA words per weight-buffer
row instead of 5) and widened on chip; a dense-activation layer keeps its zero activations in the PE. Every case checks
the outputs of every layer bit for bit (iact buffer between layers, DMA readout of the last).

Usage (from the repository root):
  venv/bin/python -m pytest -q test/cocotb_fpga/test_runtime_formats.py
"""
import pytest

import test_conv_const as conv

# id: (LAYER, layers, input width, input height, input channels, filters, environment)
RT = {"SPARSITY_RUNTIME_EN": "1"}
CASES = {
    # runtime build, mixed formats between layers
    "rt_stack_c4_f4_10_01":     ("Convolution_Stack", 2, 8, 4, 4, 4, dict(RT, OPENEYE_LAYER_MODES="10,01")),
    "rt_stack_c4_f4_00_11":     ("Convolution_Stack", 2, 8, 4, 4, 4, dict(RT, OPENEYE_LAYER_MODES="00,11")),
    "rt_stack_c4_f16_01_10":    ("Convolution_Stack", 2, 8, 4, 4, 16, dict(RT, OPENEYE_LAYER_MODES="01,10")),
    "rt_cpc_c2_f8_10_00":       ("Conv_Pool_Conv", 3, 8, 4, 2, 8, dict(RT, OPENEYE_LAYER_MODES="10,-,00")),
    "rt_cpc_c2_f8_11":          ("Conv_Pool_Conv", 3, 8, 4, 2, 8, dict(RT)),
    # runtime build, dense weights with 3 and 5 filters per PE (bug #48, column-aligned blocks)
    "rt_single_c4_f6_10":       ("Convolution_Single", 1, 8, 4, 4, 6, dict(RT, OPENEYE_LAYER_MODES="10")),
    "rt_single_c4_f10_00":      ("Convolution_Single", 1, 8, 4, 4, 10, dict(RT, OPENEYE_LAYER_MODES="00")),
    # fixed builds: (0, 1) at system level, (1, 0) with an odd filter count per PE
    "fixed01_stack_c4_f4":      ("Convolution_Stack", 2, 8, 4, 4, 4, {"IACT_SPARSITY_EN": "0", "WGHT_SPARSITY_EN": "1"}),
    "fixed01_cpc_c2_f8":        ("Conv_Pool_Conv", 3, 8, 4, 2, 8, {"IACT_SPARSITY_EN": "0", "WGHT_SPARSITY_EN": "1"}),
    "fixed10_single_c4_f6":     ("Convolution_Single", 1, 8, 4, 4, 6, {"WGHT_SPARSITY_EN": "0"}),
}


@pytest.mark.parametrize("case", list(CASES))
def test_runtime_formats(case, request, monkeypatch):
    layer, layers, width, height, channels, filters, env = CASES[case]
    for name in ("SPARSITY_EN", "IACT_SPARSITY_EN", "WGHT_SPARSITY_EN", "SPARSITY_RUNTIME_EN", "OPENEYE_LAYER_MODES",
                 "OPENEYE_ALLOW_UNSUPPORTED"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("OPENEYE_SEED", "1")
    monkeypatch.setattr(conv, "INPUT_SIZE_X", width)
    monkeypatch.setattr(conv, "NUM_FILTERS", filters)
    monkeypatch.setattr(conv, "NUM_GLB_PSUM", 4)
    conv._run_conv_const(layer, 8, 2, num_glb_iact=1, input_channels=channels, request=request, input_height=height,
                         random_data=True, expect_layers=layers)
