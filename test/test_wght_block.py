# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Weight block length of option C (N:M0 plan doc/experiments/2026-12-17_nm0_proposal/plan.md, steps P1.2 / P1.4):
wght_stream_mapper.longest_wght_block, the longest encoded CSC block (conv_wght_encoding.encoded_words of
ConvWghtStreamMapper.pe_columns) over every pass and active PE of a convolution.

P1.2 part (this file grows in P1.4):
  * the result equals an independent count: the blocks get_wght_stream itself hands to encode_columns, measured up to
    their first FILLER word;
  * on weights projected by the column rule (models/nm0_mask.py) it is W x used_iact_per_PE (48 / 24 words on
    VGG16-narrow), without zero weights it is the dense block;
  * a layer's weight stream does not depend on the layer_repetition its mapper is built with (get_wght_stream sets it
    to every pass in turn), so one block length per layer is valid for every repetition;
  * dense weights (WGHT_SPARSITY_EN = 0) are refused, and so is a block longer than the dense one.
VGG16-narrow untrained (the block depends on the zero pattern, not on the training) on the platform of the model runs
(tools/nm0_geometry.build_layers); weights set directly in the DRAM layout [c][f][column][row]. Python only, no RTL.
"""
import math
import os
import sys

import numpy as np
import pytest

os.environ.setdefault("CUDA_VISIBLE_DEVICES", "-1")
torch = pytest.importorskip("torch")
pytest.importorskip("onnx")
pytest.importorskip("onnxruntime")

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir)
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "models"))
import nm0_geometry as geo  # noqa: E402
import nm0_mask as nm  # noqa: E402
from cifar_vgg import CifarVGG, fold_batchnorm  # noqa: E402
from open_eye import conv_wght_encoding as cwe  # noqa: E402
from open_eye import wght_stream_mapper as wsm  # noqa: E402

CONVS = (1, 5, 8)                                   # K = 1, 2, 4 on this build


@pytest.fixture(scope="module")
def vgg():
    torch.manual_seed(0)
    net = fold_batchnorm(CifarVGG("vgg16_narrow", batch_norm=True).eval())
    calibration = np.random.default_rng(0).standard_normal((8, 3, 32, 32)).astype(np.float32)
    model, lps, params = geo.build_layers(net, calibration)
    return model, lps, params, geo.conv_geometry(model, lps, params)


def torch_weights(g, lp, rng):
    """Non-zero int8-range weights in PyTorch order [f][c][row][column]."""
    shape = (lp.filters, g["channels"], lp.kernel_size[1], lp.kernel_size[0])
    w = rng.integers(1, 64, size=shape) * rng.choice([-1, 1], size=shape)
    return w


def dram_weights(w, lp):
    """PyTorch order -> DRAM weights[c][f][column][row], padding channels (conv 0) zero."""
    d = np.zeros((lp.input_shape[3], lp.filters, lp.kernel_size[0], lp.kernel_size[1]), dtype=np.int64)
    d[:w.shape[1]] = w.transpose(1, 0, 3, 2)
    return d.tolist()


def stream_blocks(params, lp, weights, monkeypatch, layer_repetition=0):
    """Lengths of the PE blocks get_wght_stream encodes (up to the first FILLER word) and the stream itself."""
    blocks, original = [], cwe.encode_columns
    filler = [list(e) for e in cwe.FILLER]

    def capture(columns, macs, block_words, spad_words):
        spad = original(columns, macs, block_words, spad_words)
        blocks.append(next((i for i, word in enumerate(spad[:block_words]) if word == filler), block_words))
        return spad
    monkeypatch.setattr(cwe, "encode_columns", capture)
    stream = wsm.ConvWghtStreamMapper(params, lp, layer_repetition, weights, 0).get_wght_stream()
    monkeypatch.setattr(cwe, "encode_columns", original)
    return blocks, stream


def layer(vgg, conv):
    model, lps, params, geometry = vgg
    g = geometry[conv]
    return params, lps[g["layer"]], g


@pytest.mark.parametrize("conv", CONVS)
@pytest.mark.parametrize("density", [0.5, 0.25])
def test_column_rule_weights_give_w_words_per_column(vgg, conv, density, monkeypatch):
    params, lp, g = layer(vgg, conv)
    monkeypatch.delenv("OPENEYE_WGHT_LAYOUT", raising=False)
    rng = np.random.default_rng(conv)
    w = torch_weights(g, lp, rng)
    budget = nm.budget(density, g["M0"])
    w = w * nm.project(np.abs(w) + rng.random(w.shape), g["K"], g["M0"], budget)
    assert nm.violations(w, g["K"], g["M0"], budget) == 0
    weights = dram_weights(w, lp)
    longest = wsm.longest_wght_block(params, lp, weights)
    blocks, _ = stream_blocks(params, lp, weights, monkeypatch)
    assert longest == max(blocks)
    assert longest == budget // 2 * lp.used_iact_per_PE                 # W words per column, every PE full
    assert min(blocks) == longest
    assert longest < math.ceil(lp.used_wght_per_PE / params.PARALLEL_MACS)


@pytest.mark.parametrize("conv", CONVS)
def test_random_zeros_match_the_stream_blocks(vgg, conv, monkeypatch):
    """Unstructured zeros: PE blocks of different lengths; the result is the longest of them."""
    params, lp, g = layer(vgg, conv)
    monkeypatch.delenv("OPENEYE_WGHT_LAYOUT", raising=False)
    rng = np.random.default_rng(10 + conv)
    w = torch_weights(g, lp, rng) * (rng.random((lp.filters, g["channels"], lp.kernel_size[1],
                                                 lp.kernel_size[0])) < 0.3)
    weights = dram_weights(w, lp)
    blocks, _ = stream_blocks(params, lp, weights, monkeypatch)
    assert len(set(blocks)) > 1                                          # the case the maximum is for
    assert wsm.longest_wght_block(params, lp, weights) == max(blocks)


@pytest.mark.parametrize("conv", CONVS)
def test_no_zero_weights_give_the_dense_block(vgg, conv, monkeypatch):
    params, lp, g = layer(vgg, conv)
    monkeypatch.delenv("OPENEYE_WGHT_LAYOUT", raising=False)
    weights = dram_weights(torch_weights(g, lp, np.random.default_rng(20 + conv)), lp)
    assert wsm.longest_wght_block(params, lp, weights) == math.ceil(lp.used_wght_per_PE / params.PARALLEL_MACS)


def test_conv0_padding_channel_shortens_the_block(vgg, monkeypatch):
    """Conv 0 has 3 input channels padded to 4 (#45): the columns of the padding channel are all zero and encode to
    one word, so even without zero weights its block is shorter than the dense one (75 of 96 words here)."""
    params, lp, g = layer(vgg, 0)
    monkeypatch.delenv("OPENEYE_WGHT_LAYOUT", raising=False)
    assert g["channels"] == 3 and lp.input_shape[3] == 4
    weights = dram_weights(torch_weights(g, lp, np.random.default_rng(30)), lp)
    longest = wsm.longest_wght_block(params, lp, weights)
    blocks, _ = stream_blocks(params, lp, weights, monkeypatch)
    assert longest == max(blocks) < math.ceil(lp.used_wght_per_PE / params.PARALLEL_MACS)


def test_stream_does_not_depend_on_the_layer_repetition(vgg, monkeypatch):
    """get_wght_stream walks every pass itself: mappers built with different layer_repetition values (the testbench
    builds one per repetition, in child processes) stream the same weights, so one block length fits them all."""
    params, lp, g = layer(vgg, 8)
    monkeypatch.delenv("OPENEYE_WGHT_LAYOUT", raising=False)
    assert lp.needed_wght_transmissions > 1 or lp.needed_total_transmissions > 1
    rng = np.random.default_rng(40)
    w = torch_weights(g, lp, rng) * (rng.random((lp.filters, g["channels"], lp.kernel_size[1],
                                                 lp.kernel_size[0])) < 0.4)
    weights = dram_weights(w, lp)
    reps = sorted({0, 1, lp.needed_total_transmissions - 1, lp.needed_wght_transmissions - 1})
    streams = [stream_blocks(params, lp, weights, monkeypatch, rep)[1] for rep in reps]
    assert all(s == streams[0] for s in streams[1:])


def test_inactive_pes_do_not_count(vgg, monkeypatch):
    """Every PE computes on every conv of this build, so mark the PEs with the longest block inactive (as computing_mx
    does on builds with idle PEs): the result is then the longest block of the others, as get_wght_stream streams."""
    import copy
    params, lp, g = layer(vgg, 5)
    monkeypatch.delenv("OPENEYE_WGHT_LAYOUT", raising=False)
    rng = np.random.default_rng(70)
    w = torch_weights(g, lp, rng) * (rng.random((lp.filters, g["channels"], lp.kernel_size[1],
                                                 lp.kernel_size[0])) < 0.3)
    weights = dram_weights(w, lp)
    mapper = wsm.ConvWghtStreamMapper(params, lp, 0, weights, 0)
    per_pe = {}
    for rep in range(lp.needed_wght_transmissions):
        mapper.layer_repetition = rep
        for x in range(params.Clusters_X):
            for y in range(params.Clusters_Y):
                for r in range(params.Wght_Routers):
                    words = cwe.encoded_words(mapper.pe_columns(x, y, r), params.PARALLEL_MACS)
                    per_pe[(x, y, r)] = max(per_pe.get((x, y, r), 0), words)
    top = max(per_pe.values())
    idle = [pe for pe, words in per_pe.items() if words == top]
    others = max(words for words in per_pe.values() if words < top)
    assert len(idle) < len(per_pe)
    mx = copy.deepcopy(lp.computing_mx)
    for x, y, r in idle:
        mx[x][y][r][0] = 0
    monkeypatch.setattr(lp, "computing_mx", mx)
    blocks, _ = stream_blocks(params, lp, weights, monkeypatch)
    assert wsm.longest_wght_block(params, lp, weights) == max(blocks) == others


def test_dense_weights_are_refused(vgg, monkeypatch):
    params, lp, g = layer(vgg, 1)
    weights = dram_weights(torch_weights(g, lp, np.random.default_rng(50)), lp)
    monkeypatch.setattr(params, "WGHT_SPARSITY_EN", 0)
    with pytest.raises(ValueError, match="dense weights"):
        wsm.longest_wght_block(params, lp, weights)


def test_block_longer_than_dense_is_refused(vgg, monkeypatch):
    params, lp, g = layer(vgg, 1)
    weights = dram_weights(torch_weights(g, lp, np.random.default_rng(60)), lp)
    dense = math.ceil(lp.used_wght_per_PE / params.PARALLEL_MACS)
    monkeypatch.setattr(cwe, "encoded_words", lambda columns, macs: dense + 1)
    with pytest.raises(ValueError, match="exceed the dense block"):
        wsm.longest_wght_block(params, lp, weights)
