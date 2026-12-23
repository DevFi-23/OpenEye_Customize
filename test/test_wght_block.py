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
P1.3 part (OPENEYE_WGHT_BLOCK, test_utils_main.set_wght_block, layer_parameters.wght_words_per_pe). Since 2026-12-23
longest is the default (plan decision D9): "flag on" = unset, empty or longest, "flag off" = dense:
  * unset and empty give the block, registers and stream of longest; with OPENEYE_WGHT_LAYOUT=dense and the flag unset
    the dense block applies;
  * flag off: nothing set, block, trans_cycles_wght and registers as before; a block left by an earlier call is removed;
  * flag on: the block is longest_wght_block, trans_cycles_wght = passes x block x DMA words per PE word = the weight
    stream's length; of all status registers only used_wght_per_PE and trans_cycles_wght change; trans_cycles_iact /
    trans_cycles_psum keep their values (set_bias_per_filter changes trans_cycles_psum after calculate_transmission_cycles);
  * no effect on dense weights (WGHT_SPARSITY_EN = 0), pooling and Dense layers; an unknown flag value, an explicit
    longest with OPENEYE_WGHT_LAYOUT=dense and a block outside 1 ... dense are refused; write_stream logs the block.
P1.4 part (the plan's items 3-6 are the tests above):
  * item 1: encoded_words = the words encode_columns writes before its first FILLER word, on random PEs whose columns
    include all-zero columns, columns with only the last position non-zero, columns ending in zeros, zero-free columns
    and runs of more than 15 zeros; no encoded word is a FILLER or an all-zero word; a block one word shorter is
    refused;
  * item 2: without zero weights the flag changes nothing on conv 1-12: block = dense, same registers, same stream
    (conv 0 is the exception, its padding channel: test_conv0_padding_channel_shortens_the_block; only with an
    all-zero padding channel, as here: the cocotb testbench sets its weights to channel_pad.PAD_WEIGHT = 1, so on the
    RTL conv 0 keeps the dense block unless its own weights have zeros).
VGG16-narrow untrained (the block depends on the zero pattern, not on the training) on the platform of the model runs
(tools/nm0_geometry.build_layers); weights set directly in the DRAM layout [c][f][column][row]. Python only, no RTL.
"""
import copy
import logging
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
from open_eye import DRAM  # noqa: E402
from open_eye import generator  # noqa: E402
from open_eye import layer_parameters as lpm  # noqa: E402
from open_eye import stream_dicts as strdic  # noqa: E402
from open_eye import test_utils_main as tum  # noqa: E402
from open_eye.conv_mapper import ConvMapper  # noqa: E402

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
    one word, so even without zero weights its block is shorter than the dense one (75 of 96 words here).
    This is the Python path (DRAMContents, padding channel all zero). The cocotb testbench fills the padding channel's
    weights with channel_pad.PAD_WEIGHT = 1 (channel_pad.fill_padding_channels, bug #22), so there the block stays 96
    (doc/experiments/2026-12-21_nm0_p1.md, section 7.3)."""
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


# ---------------------------------------------------------------- P1.3: OPENEYE_WGHT_BLOCK (default: longest)

@pytest.fixture(scope="module")
def vgg_dram(vgg):
    model, lps, params, geometry = vgg
    dram = DRAM.DRAMContents(model, lps)
    dram.write_initial_data_to_dram(model, lps, 0, 0, seed=0)
    return dram


def projected_layer(vgg, vgg_dram, conv, density):
    """A fresh copy of the conv's layer parameters and its DRAM content, weights projected by the column rule."""
    model, lps, params, geometry = vgg
    g = geometry[conv]
    lp = copy.deepcopy(lps[g["layer"]])
    rng = np.random.default_rng(100 + conv)
    w = torch_weights(g, lp, rng)
    budget = nm.budget(density, g["M0"])
    w = w * nm.project(np.abs(w) + rng.random(w.shape), g["K"], g["M0"], budget)
    n = g["layer"]
    return params, lp, [vgg_dram.fmap[n], dram_weights(w, lp), vgg_dram.bias[n]], budget


def registers_and_stream(params, lp, content, monkeypatch):
    """Status register values (the dict ConvMapper packs) and the stream of repetition 0, built in this process."""
    captured = {}
    original = generator.pack_registers

    def capture(values, *args, **kwargs):
        captured.update(values)
        return original(values, *args, **kwargs)
    monkeypatch.setattr(generator, "pack_registers", capture)
    with geo.platform_env():
        mapper = ConvMapper(params, copy.deepcopy(lp), 0, content, 0, 0)
        mapper.make_stream()
    monkeypatch.setattr(generator, "pack_registers", original)
    return captured, mapper.get_stream()


def dma_words_per_pe_word(params):
    return math.ceil(params.NUM_GLB_WGHT * params.Clusters * params.WGHT_Trans_Bitwidth / params.DMA_BITWIDTH)


@pytest.mark.parametrize("value", (None, ""))
def test_longest_is_the_default(vgg, vgg_dram, value, monkeypatch):
    """Unset or empty: same block, registers and stream as OPENEYE_WGHT_BLOCK=longest, shorter than the dense block."""
    monkeypatch.delenv("OPENEYE_WGHT_LAYOUT", raising=False)
    params, lp, content, budget = projected_layer(vgg, vgg_dram, 8, 0.25)
    explicit = copy.deepcopy(lp)
    monkeypatch.setenv("OPENEYE_WGHT_BLOCK", "longest")
    block = tum.set_wght_block(params, explicit, content[1])
    if value is None:
        monkeypatch.delenv("OPENEYE_WGHT_BLOCK")
    else:
        monkeypatch.setenv("OPENEYE_WGHT_BLOCK", value)
    assert tum.set_wght_block(params, lp, content[1]) == block < math.ceil(lp.used_wght_per_PE / params.PARALLEL_MACS)
    assert lp.trans_cycles_wght == explicit.trans_cycles_wght
    assert registers_and_stream(params, lp, content, monkeypatch) \
        == registers_and_stream(params, explicit, content, monkeypatch)


@pytest.mark.parametrize("layout", ("dense", "dense_nocheck"))
@pytest.mark.parametrize("value", (None, "dense"))
def test_dense_layout_gets_the_dense_block(vgg, vgg_dram, layout, value, monkeypatch):
    """The experiment hook OPENEYE_WGHT_LAYOUT streams every weight: the default must not shorten its block, and must
    not refuse it either (only an explicit longest does, test_bad_values_are_refused)."""
    params, lp, content, budget = projected_layer(vgg, vgg_dram, 1, 0.25)
    before = lp.trans_cycles_wght
    monkeypatch.setenv("OPENEYE_WGHT_LAYOUT", layout)
    if value is None:
        monkeypatch.delenv("OPENEYE_WGHT_BLOCK", raising=False)
    else:
        monkeypatch.setenv("OPENEYE_WGHT_BLOCK", value)
    assert tum.set_wght_block(params, lp, content[1]) is None
    assert not hasattr(lp, "wght_block_words") and lp.trans_cycles_wght == before


def test_all_zero_weights_give_one_word_per_column(vgg, vgg_dram, monkeypatch):
    """The shortest block: a convolution whose weights are all zero still sends one (end) word per column, never an
    empty block."""
    monkeypatch.delenv("OPENEYE_WGHT_BLOCK", raising=False)
    monkeypatch.delenv("OPENEYE_WGHT_LAYOUT", raising=False)
    params, lp, content, budget = projected_layer(vgg, vgg_dram, 5, 0.25)
    zeros = (np.asarray(content[1]) * 0).tolist()
    assert tum.set_wght_block(params, lp, zeros) == lp.used_iact_per_PE


def test_flag_off_changes_nothing(vgg, vgg_dram, monkeypatch):
    monkeypatch.setenv("OPENEYE_WGHT_BLOCK", "dense")
    params, lp, content, budget = projected_layer(vgg, vgg_dram, 1, 0.25)
    before = lp.trans_cycles_wght
    assert tum.set_wght_block(params, lp, content[1]) is None
    assert not hasattr(lp, "wght_block_words") and lp.trans_cycles_wght == before
    assert lpm.wght_words_per_pe(lp, params) == math.ceil(lp.used_wght_per_PE / params.PARALLEL_MACS)


@pytest.mark.parametrize("conv", CONVS)
@pytest.mark.parametrize("density", [0.5, 0.25])
def test_flag_on_sets_the_block_and_trans_cycles(vgg, vgg_dram, conv, density, monkeypatch):
    monkeypatch.setenv("OPENEYE_WGHT_BLOCK", "longest")
    monkeypatch.delenv("OPENEYE_WGHT_LAYOUT", raising=False)
    params, lp, content, budget = projected_layer(vgg, vgg_dram, conv, density)
    iact, psum = lp.trans_cycles_iact, lp.trans_cycles_psum
    block = tum.set_wght_block(params, lp, content[1], layer_number=conv)
    assert block == lp.wght_block_words == budget // 2 * lp.used_iact_per_PE
    assert lpm.wght_words_per_pe(lp, params) == block
    assert lp.trans_cycles_wght == lp.needed_wght_transmissions * block * dma_words_per_pe_word(params)
    assert (lp.trans_cycles_iact, lp.trans_cycles_psum) == (iact, psum)     # only the weight part recomputed


@pytest.mark.parametrize("conv", (1, 8))
def test_only_the_block_registers_change(vgg, vgg_dram, conv, monkeypatch):
    """Flag on against flag off on the same layer: of the status registers only used_wght_per_PE and
    trans_cycles_wght change; the weight stream is passes x block x DMA words long, the other sections are equal."""
    monkeypatch.delenv("OPENEYE_WGHT_LAYOUT", raising=False)
    params, lp, content, budget = projected_layer(vgg, vgg_dram, conv, 0.5)
    monkeypatch.setenv("OPENEYE_WGHT_BLOCK", "dense")
    off_lp = copy.deepcopy(lp)
    tum.set_wght_block(params, off_lp, content[1])
    regs_off, stream_off = registers_and_stream(params, off_lp, content, monkeypatch)
    monkeypatch.setenv("OPENEYE_WGHT_BLOCK", "longest")
    block = tum.set_wght_block(params, lp, content[1])
    regs_on, stream_on = registers_and_stream(params, lp, content, monkeypatch)
    changed = {k for k in regs_off if regs_off[k] != regs_on[k]}
    assert changed == {"used_wght_per_PE", "trans_cycles_wght"}
    assert regs_on["used_wght_per_PE"] == block < regs_off["used_wght_per_PE"]
    wght = strdic.stream_parallel_dict["wght"]
    assert len(stream_on[wght]) == regs_on["trans_cycles_wght"] == lp.trans_cycles_wght
    assert len(stream_off[wght]) == regs_off["trans_cycles_wght"]
    for name, index in strdic.stream_parallel_dict.items():
        if name not in ("status", "wght"):
            assert stream_on[index] == stream_off[index], name


def test_flag_off_after_on_removes_the_block(vgg, vgg_dram, monkeypatch):
    monkeypatch.delenv("OPENEYE_WGHT_LAYOUT", raising=False)
    params, lp, content, budget = projected_layer(vgg, vgg_dram, 5, 0.25)
    dense_cycles = lp.trans_cycles_wght
    monkeypatch.setenv("OPENEYE_WGHT_BLOCK", "longest")
    assert tum.set_wght_block(params, lp, content[1]) < math.ceil(lp.used_wght_per_PE / params.PARALLEL_MACS)
    assert lp.trans_cycles_wght < dense_cycles
    monkeypatch.setenv("OPENEYE_WGHT_BLOCK", "dense")
    assert tum.set_wght_block(params, lp, content[1]) is None
    assert not hasattr(lp, "wght_block_words") and lp.trans_cycles_wght == dense_cycles


def test_no_effect_on_dense_weights_pooling_and_dense_layers(vgg, vgg_dram, monkeypatch):
    model, lps, params, geometry = vgg
    monkeypatch.setenv("OPENEYE_WGHT_BLOCK", "longest")
    p, lp, content, budget = projected_layer(vgg, vgg_dram, 1, 0.25)
    dense_params = copy.copy(params)
    dense_params.WGHT_SPARSITY_EN = 0
    assert tum.set_wght_block(dense_params, lp, content[1]) is None and not hasattr(lp, "wght_block_words")
    for n, other in enumerate(lps):
        if "Conv" in str(other.layer_name):
            continue
        other = copy.deepcopy(other)
        before = other.trans_cycles_wght
        assert tum.set_wght_block(params, other, vgg_dram.weights[n]) is None, other.layer_name
        assert not hasattr(other, "wght_block_words") and other.trans_cycles_wght == before


def test_bad_values_are_refused(vgg, vgg_dram, monkeypatch):
    params, lp, content, budget = projected_layer(vgg, vgg_dram, 1, 0.5)
    monkeypatch.setenv("OPENEYE_WGHT_BLOCK", "shortest")
    with pytest.raises(ValueError, match="OPENEYE_WGHT_BLOCK=shortest"):
        tum.set_wght_block(params, lp, content[1])
    monkeypatch.setenv("OPENEYE_WGHT_BLOCK", "longest")
    monkeypatch.setenv("OPENEYE_WGHT_LAYOUT", "dense")
    with pytest.raises(ValueError, match="OPENEYE_WGHT_LAYOUT=dense"):
        tum.set_wght_block(params, lp, content[1])
    dense = math.ceil(lp.used_wght_per_PE / params.PARALLEL_MACS)
    for block in (0, dense + 1):
        lp.wght_block_words = block
        with pytest.raises(ValueError, match="wght_block_words"):
            lpm.wght_words_per_pe(lp, params)


def test_write_stream_uses_and_logs_the_block(vgg, vgg_dram, monkeypatch, caplog):
    """The whole path with the default (flag unset): write_stream sets the block in the parent, the child streams it."""
    monkeypatch.delenv("OPENEYE_WGHT_BLOCK", raising=False)
    monkeypatch.delenv("OPENEYE_WGHT_LAYOUT", raising=False)
    params, lp, content, budget = projected_layer(vgg, vgg_dram, 8, 0.25)
    with caplog.at_level(logging.INFO, logger="cocotb"), geo.platform_env():
        streams = tum.write_stream(params, lp, content, 0, 0, layer_number=8)
    block = budget // 2 * lp.used_iact_per_PE
    assert "layer 8: weight block %d of %d words" % (block, math.ceil(lp.used_wght_per_PE / params.PARALLEL_MACS)) \
        in caplog.text
    wght = strdic.stream_parallel_dict["wght"]
    assert len(streams[0][wght]) == lp.needed_wght_transmissions * block * dma_words_per_pe_word(params)


# ---------------------------------------------------------------- P1.4: items 1 and 2 of the plan

FILLER_WORD = [list(e) for e in cwe.FILLER]
ZERO_WORD = [[0, 0], [0, 0]]


def random_column(rng, length, kind):
    """One column of the given kind; values are non-zero int8 where non-zero."""
    def nonzero(n):
        return (rng.integers(1, 128, size=n) * rng.choice([-1, 1], size=n)).tolist()
    if kind == "zero":
        return [0] * length
    if kind == "last_only":
        return [0] * (length - 1) + nonzero(1)
    if kind == "full":
        return nonzero(length)
    column = [v if rng.random() < rng.uniform(0.1, 0.9) else 0 for v in nonzero(length)]
    if kind == "last_zero":
        column[-1] = 0
        if rng.random() < 0.5 and length > 2:
            column[-2] = 0
    return column


KINDS = ("zero", "last_only", "last_zero", "full", "random")


def encoded_prefix(spad, block_words):
    """Words before the first FILLER word of an encode_columns block (block_words when there is none)."""
    return next((i for i, word in enumerate(spad[:block_words]) if word == FILLER_WORD), block_words)


@pytest.mark.parametrize("length", [16, 15, 9, 4, 40])
def test_encoded_words_is_the_block_before_filler(length):
    """Plan P1.4 item 1. Column lengths: 16 (M0 of the model runs), odd ones, a short one, and 40 (runs of more than
    15 zeros, cut by (0, 15) entries)."""
    rng = np.random.default_rng(length)
    seen, checked = set(), 0
    for _ in range(300):
        kinds = [KINDS[k] for k in rng.integers(0, len(KINDS), size=int(rng.integers(1, 13)))]
        columns = [random_column(rng, length, kind) for kind in kinds]
        try:
            words = cwe.encoded_words(columns, 2)
        except ValueError:
            # a column the RTL cannot take without an all-zero word (e.g. [1, 2, 0]): encode_columns refuses it too
            with pytest.raises(ValueError, match="all-zero word"):
                cwe.encode_columns(columns, 2, 10 ** 4, 10 ** 4)
            continue
        seen.update(kinds)
        checked += 1
        for extra in (0, 1, 3):
            block = words + extra
            spad = cwe.encode_columns(columns, 2, block, block + 2)
            assert encoded_prefix(spad, block) == words
            assert spad[words:block] == [FILLER_WORD] * extra
            assert all(word not in (FILLER_WORD, ZERO_WORD) for word in spad[:words])
        with pytest.raises(ValueError, match="encoded columns need %d words" % words):
            cwe.encode_columns(columns, 2, words - 1, words + 2)
    assert seen == set(KINDS) and checked > 200


@pytest.mark.parametrize("conv", CONVS)
def test_no_zero_weights_flag_on_equals_flag_off(vgg, vgg_dram, conv, monkeypatch):
    """Plan P1.4 item 2: without zero weights the longest block is the dense one, so the flag leaves the registers and
    every section of the stream as they are."""
    model, lps, params, geometry = vgg
    monkeypatch.delenv("OPENEYE_WGHT_LAYOUT", raising=False)
    g = geometry[conv]
    lp = copy.deepcopy(lps[g["layer"]])
    n = g["layer"]
    content = [vgg_dram.fmap[n], dram_weights(torch_weights(g, lp, np.random.default_rng(200 + conv)), lp),
               vgg_dram.bias[n]]
    monkeypatch.setenv("OPENEYE_WGHT_BLOCK", "dense")
    off_lp = copy.deepcopy(lp)
    assert tum.set_wght_block(params, off_lp, content[1]) is None
    regs_off, stream_off = registers_and_stream(params, off_lp, content, monkeypatch)
    monkeypatch.setenv("OPENEYE_WGHT_BLOCK", "longest")
    assert tum.set_wght_block(params, lp, content[1]) == math.ceil(lp.used_wght_per_PE / params.PARALLEL_MACS)
    assert lp.trans_cycles_wght == off_lp.trans_cycles_wght
    regs_on, stream_on = registers_and_stream(params, lp, content, monkeypatch)
    assert regs_on == regs_off
    assert stream_on == stream_off
