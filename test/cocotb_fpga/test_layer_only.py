# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Isolated layer runs (OPENEYE_LAYER_ONLY, tools/run_layers.py; idea of upstream 5a09d85, 2026-12-06).

Every layer of a small net is simulated alone: the layers before it are computed in Python, its input is written into
BUFFER_A as the layer before would have left it (rtl_test_utils.preload_iact_storage: convolution, pooling and Dense
inputs), only its stream is sent, and its result is checked as in the full run (the output for the last layer, the
iact buffer for the others). A wrong preload image or state that an isolated layer misses shows up as a failure here.
Random data, seed 1.
"""
import json
import os

import pytest

import test_conv_const as tc

# id: (layer mode, width, height, input channels, filters, output size, layers)
NETS = {
    "conv_pool_conv": ("Conv_Pool_Conv", 8, 4, 2, 8, 1, 3),
    "conv_dense": ("Conv_Dense", 8, 4, 4, 8, 10, 2),
}
CASES = [(net, n) for net, spec in NETS.items() for n in range(spec[-1])]


def _run(net, request, monkeypatch, **env):
    mode, width, height, channels, filters, output_size, layers = NETS[net]
    monkeypatch.setenv("OPENEYE_SEED", "1")
    monkeypatch.setenv("OUTPUT_SIZE", str(output_size))
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(tc, "INPUT_SIZE_X", width)
    monkeypatch.setattr(tc, "NUM_FILTERS", filters)
    tc._run_conv_const(mode, 8, 2, num_glb_iact=1, input_channels=channels, request=request, input_height=height,
                       random_data=True, expect_layers=layers)


@pytest.mark.parametrize("net, layer", CASES, ids=[f"{net}_layer{n}" for net, n in CASES])
def test_layer_only(net, layer, request, monkeypatch):
    _run(net, request, monkeypatch, OPENEYE_LAYER_ONLY=str(layer))
    log = open(os.path.join(tc.sim_dir(request.node.nodeid), "cocotb_sim.log"), errors="replace").read()
    assert log.count("Send stream No.") == 1, "an isolated run sends one stream"
    if layer > 0:
        assert "Isolated layer:" in log, "the input of the layer was not written into BUFFER_A"


def test_layer_count_only(request, monkeypatch):
    _run("conv_pool_conv", request, monkeypatch, OPENEYE_LAYER_COUNT_ONLY="1")
    with open(os.path.join(tc.sim_dir(request.node.nodeid), "layers.json")) as f:
        assert json.load(f) == {"layers": 3}
