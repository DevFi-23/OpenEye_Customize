# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""N:M0 column geometry (plan doc/experiments/2026-12-17_nm0_proposal/plan.md, step P0.1): the formula of
tools/nm0_geometry.py,

    filter f = p * M0 * K + j * K + o      (column of group (p, o), input channel c, kernel row ky, kernel column kx)

checked against the toolchain itself on VGG16-narrow and the platform of the model runs (test_onnx_model_flow.PLATFORM):

  * every column the weight mapper hands to the CSC encoder (ConvWghtStreamMapper.write_wght_data_storage ->
    conv_wght_encoding.encode_columns), for every pass and every active PE of all 13 convs, holds the weights of one
    (c, ky, kx) and the filters [b, b + K, ..., b + (M0 - 1) K] with b mod (M0 K) < K, and the columns cover every
    weight of the layer (each weight a unique id in DRAM, so nothing can hide);
  * the toolchain keeps the PyTorch filter order (DRAM weights[c][f][column][row] = round(torch weight[f][c][row]
    [column] / scale)), so a mask built on the PyTorch weights lands on the columns the mapper forms;
  * K and M0 per conv equal the proposal's (doc/experiments/2026-12-17_nm0_proposal/analysis.json) and do not depend
    on the sparsity mode.
The model is an untrained VGG16-narrow (the geometry does not depend on the weights): no checkpoint, no dataset needed
except for the command-line test. Python only, no RTL.
"""
import json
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
from cifar_vgg import CifarVGG, fold_batchnorm  # noqa: E402
from open_eye import DRAM  # noqa: E402
from open_eye import conv_wght_encoding as cwe  # noqa: E402
from open_eye import wght_stream_mapper as wsm  # noqa: E402

ANALYSIS = os.path.join(REPO, "doc", "experiments", "2026-12-17_nm0_proposal", "analysis.json")
CIFAR_CACHE = os.path.expanduser(os.path.join("~", ".keras", "datasets", "cifar-10-batches-py-target"))
K_VGG16_NARROW = [1, 1, 1, 1, 2, 2, 2, 4, 4, 4, 4, 4, 4]


def vgg16_narrow(seed=4):
    """Folded VGG16-narrow whose batch normalization is not the identity (as after training), in eval mode."""
    torch.manual_seed(seed)
    model = CifarVGG("vgg16_narrow", batch_norm=True)
    with torch.no_grad():
        for m in model.features:
            if isinstance(m, torch.nn.BatchNorm2d):
                m.running_mean.uniform_(-0.5, 0.5)
                m.running_var.uniform_(0.2, 3.0)
                m.weight.uniform_(0.5, 1.5)
                m.bias.uniform_(-0.3, 0.3)
    return fold_batchnorm(model.eval())


def calibration():
    return np.random.default_rng(0).standard_normal((8, 3, 32, 32)).astype(np.float32)


@pytest.fixture(scope="module")
def vgg():
    net = vgg16_narrow()
    model, lps, params = geo.build_layers(net, calibration())
    convs = [m for m in net.features if isinstance(m, torch.nn.Conv2d)]
    return net, convs, model, lps, params


def test_column_slot_and_filters():
    for K in (1, 2, 4):
        for M0 in (16, 8, 4):
            F = 4 * M0 * K
            seen = []
            for p in range(F // (M0 * K)):
                for o in range(K):
                    col = geo.column_filters(p, o, K, M0)
                    assert len(col) == M0 and col[0] % (M0 * K) == o
                    for j, f in enumerate(col):
                        assert geo.column_slot(f, K, M0) == (p, o, j)
                    seen += col
            assert sorted(seen) == list(range(F))                # every filter in exactly one column slot


def test_geometry_matches_the_proposal(vgg):
    """K, M0, passes, sets per conv as analysis.json (built through capacity.py's model description) has them."""
    net, convs, model, lps, params = vgg
    g = geo.conv_geometry(model, lps, params)
    assert [x["K"] for x in g] == K_VGG16_NARROW
    assert [x["M0"] for x in g] == [16] * 13
    assert [x["filters"] for x in g] == [c.out_channels for c in convs]
    assert [x["channels"] for x in g] == [c.in_channels for c in convs]                 # the model's: 3 at conv 0
    assert g[0]["hw_channels"] == 4 and all(x["hw_channels"] == x["channels"] for x in g[1:])   # padding channel
    assert all(x["full_passes"] and x["passes"] == x["filters"] // (x["M0"] * x["K"]) for x in g)
    assert all(x["column_words"] == 8 and x["used_iact_per_PE"] == 12 for x in g)
    with open(ANALYSIS) as f:
        proposal = json.load(f)["geometry"]["CR2 CC2 X4 Y3 (gốc)"]
    keys = ("K", "M0", "sets", "passes", "filters", "used_iact_per_PE", "full_passes")
    assert [{k: x[k] for k in keys} for x in g] == [{k: x[k] for k in keys} for x in proposal]


@pytest.mark.parametrize("conv", range(13))
def test_mapper_columns_follow_the_formula(vgg, conv, monkeypatch):
    """Weight id = 1 + index of (c, f, column, row): every column the encoder receives decodes to one (c, ky, kx) and
    the filters of the formula; the columns cover every weight and each distinct column is sent equally often (the
    clusters that share a group get the same copy)."""
    net, convs, model, lps, params = vgg
    monkeypatch.delenv("OPENEYE_WGHT_LAYOUT", raising=False)
    g = geo.conv_geometry(model, lps, params)[conv]
    p = lps[g["layer"]]
    K, M0 = g["K"], g["M0"]
    C, F = p.input_shape[3], p.filters
    shape = (C, F, p.kernel_size[1], p.kernel_size[0])           # DRAM weights[c][f][column][row]
    dram = (np.arange(np.prod(shape)) + 1).reshape(shape).tolist()
    captured = []

    def capture(columns, parallel_macs, block_words, spad_words):
        captured.append(columns)
        return []
    monkeypatch.setattr(cwe, "encode_columns", capture)
    assert params.WGHT_SPARSITY_EN == 1                           # the CSC path, the one the rule is for

    counts = {}
    covered = np.zeros(int(np.prod(shape)), dtype=bool)
    for rep in range(p.needed_wght_transmissions):
        mapper = wsm.ConvWghtStreamMapper(params, p, rep, dram, 1)
        mapper.layer_repetition = rep                              # as get_wght_stream sets it
        for x in range(params.Clusters_X):
            for y in range(params.Clusters_Y):
                for r in range(params.Wght_Routers):
                    if p.computing_mx[x][y][r][0] != 1:
                        continue
                    captured.clear()
                    mapper.write_wght_data_storage(x, y, r)
                    (columns,) = captured
                    assert len(columns) == p.used_iact_per_PE
                    ids = np.asarray(columns)
                    assert ids.shape == (p.used_iact_per_PE, M0) and ids.min() >= 1   # no empty slot
                    c, f, col, row = np.unravel_index(ids - 1, shape)
                    for k in range(len(columns)):
                        assert len(set(c[k])) == len(set(col[k])) == len(set(row[k])) == 1, (rep, x, y, r, k)
                        b = int(f[k][0])
                        assert b % (M0 * K) < K, (rep, x, y, r, k, b)
                        pp, o, j = geo.column_slot(b, K, M0)
                        assert j == 0 and list(f[k]) == geo.column_filters(pp, o, K, M0), (rep, x, y, r, k)
                        key = (pp, o, int(c[k][0]), int(row[k][0]), int(col[k][0]))
                        counts[key] = counts.get(key, 0) + 1
                    covered[ids.ravel() - 1] = True
    assert covered.all(), f"{(~covered).sum()} weights in no column"
    assert len(counts) == C * F * p.kernel_size[0] * p.kernel_size[1] // M0
    assert len(set(counts.values())) == 1, sorted(set(counts.values()))


def test_toolchain_keeps_the_pytorch_filter_order(vgg):
    """DRAM weights[c][f][column][row] (DRAM.py names them [c][f][y][x]) = round(torch weight[f][c][row][column] /
    scale) for every conv: same filter f, same channel, kernel transposed; the padding channel of conv 0 is zero."""
    net, convs, model, lps, params = vgg
    dram = DRAM.DRAMContents(model, lps)
    dram.write_initial_data_to_dram(model, lps, 0, 0)
    for g in geo.conv_geometry(model, lps, params):
        n = g["layer"]
        w = convs[g["conv"]].weight.detach().numpy().astype(np.float64)       # [f][c][row][column]
        d = np.asarray(dram.weights[n], dtype=np.float64)                    # [c][f][column][row]
        assert d.shape == (g["hw_channels"], g["filters"], 3, 3)
        assert not d[g["channels"]:].any()                                   # padding channel(s)
        q = d[:g["channels"]].transpose(1, 0, 3, 2)                          # -> [f][c][row][column]
        scale = float(model[n].scale)
        assert np.abs(w - q * scale).max() <= 0.5 * scale * (1 + 1e-4), g["conv"]
        assert np.abs(q).max() == 127                                        # symmetric, per tensor


@pytest.mark.parametrize("mode", [(1, 0), (0, 1), (0, 0)])
def test_geometry_does_not_depend_on_the_sparsity_mode(vgg, mode, monkeypatch):
    net, convs, model, lps, params = vgg
    monkeypatch.setenv("IACT_SPARSITY_EN", str(mode[0]))
    monkeypatch.setenv("WGHT_SPARSITY_EN", str(mode[1]))
    model_m, lps_m, params_m = geo.build_layers(net, calibration())
    assert (params_m.IACT_SPARSITY_EN, params_m.WGHT_SPARSITY_EN) == mode
    assert geo.conv_geometry(model_m, lps_m, params_m) == geo.conv_geometry(model, lps, params)


def test_platform_env_restores(monkeypatch):
    monkeypatch.setenv("CLUSTER_ROWS", "8")
    monkeypatch.delenv("NUM_GLB_PSUM", raising=False)
    with geo.platform_env():
        assert os.environ["CLUSTER_ROWS"] == "2" and os.environ["NUM_GLB_PSUM"] == "4"
    assert os.environ["CLUSTER_ROWS"] == "8" and "NUM_GLB_PSUM" not in os.environ


@pytest.mark.skipif(not os.path.isdir(CIFAR_CACHE), reason="CIFAR-10 not in the tf.keras cache (no download here)")
def test_command_line_writes_the_geometry(vgg, tmp_path, monkeypatch, capsys):
    net, convs, model, lps, params = vgg
    path = tmp_path / "vgg.pth"
    torch.save({"arch": "vgg16_narrow", "dataset": "cifar10", "model_state_dict": net.state_dict(), "epoch": 1,
                "test_accuracy": 0.0}, path)
    monkeypatch.setenv("OPENEYE_CALIBRATION_IMAGES", "8")
    out = tmp_path / "geometry.json"
    geo.main([str(path), "--out", str(out)])
    record = json.loads(out.read_text())
    assert record["arch"] == "vgg16_narrow" and record["checkpoint"] == "vgg.pth"
    assert record["platform"] == geo.platform() and record["formula"] == geo.FORMULA
    assert record["sparsity"] == {"IACT_SPARSITY_EN": 1, "WGHT_SPARSITY_EN": 1}
    assert record["convs"] == geo.conv_geometry(model, lps, params)
    assert "written" in capsys.readouterr().out
