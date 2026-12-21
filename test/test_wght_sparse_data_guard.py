# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Weight mappers refuse sparse_data = 1 (doc/experiments/2026-12-21_nm0_p1.md section 4).

sparse_data = 1 sent every PE block through WghtStreamMapper.set_sparse_stream, the weight format before 2025-09 with an
address SPad in the stream. Since c1fec2f6 write_wght_pe returns the data SPad alone and the call failed with a
TypeError; since bug #22 the CSC encoding the RTL decodes lives in write_wght_data_storage. set_sparse_stream now raises
a ValueError that names what to use instead. Checked here: conv and Dense mappers raise it, the message reaches the
caller of write_stream (stream generation runs in child processes), and sparse_data = 0 is untouched.
VGG16-narrow untrained on the platform of the model runs (tools/nm0_geometry.build_layers). Python only, no RTL.
"""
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
from open_eye import test_utils_main as tum  # noqa: E402
from open_eye import wght_stream_mapper as wsm  # noqa: E402

MESSAGE = "sparse_data = 1"


@pytest.fixture(scope="module")
def vgg():
    torch.manual_seed(0)
    net = fold_batchnorm(CifarVGG("vgg16_narrow", batch_norm=True).eval())
    calibration = np.random.default_rng(0).standard_normal((8, 3, 32, 32)).astype(np.float32)
    model, lps, params = geo.build_layers(net, calibration)
    dram = DRAM.DRAMContents(model, lps)
    dram.write_initial_data_to_dram(model, lps, 0, 0)
    conv = geo.conv_geometry(model, lps, params)[1]["layer"]
    dense = next(i for i, lp in enumerate(lps) if "Dense" in str(lp.layer_name))
    return lps, params, dram, conv, dense


@pytest.mark.parametrize("kind", ["conv", "dense"])
def test_sparse_data_1_is_refused(vgg, kind):
    lps, params, dram, conv, dense = vgg
    layer, cls = (conv, wsm.ConvWghtStreamMapper) if kind == "conv" else (dense, wsm.DenseWghtStreamMapper)
    with pytest.raises(ValueError, match=MESSAGE):
        cls(params, lps[layer], 0, dram.weights[layer], 1).get_wght_stream()
    assert len(cls(params, lps[layer], 0, dram.weights[layer], 0).get_wght_stream()) > 0


def test_message_reaches_the_write_stream_caller(vgg):
    """write_stream builds the streams in child processes and re-raises their first error in the parent."""
    lps, params, dram, conv, dense = vgg
    content = [dram.fmap[dense], dram.weights[dense], dram.bias[dense]]
    with pytest.raises(RuntimeError, match=MESSAGE):
        tum.write_stream(params, lps[dense], content, 0, 1)


def test_set_sparse_stream_refuses_any_block(vgg):
    """The guard sits at the top of set_sparse_stream, before it reads its argument: every mapper that calls it (the
    base get_wght_stream for conv and depthwise, DenseWghtStreamMapper.get_wght_stream) stops there."""
    lps, params, dram, conv, dense = vgg
    mapper = wsm.ConvWghtStreamMapper(params, lps[conv], 0, dram.weights[conv], 0)
    with pytest.raises(ValueError, match=MESSAGE):
        mapper.set_sparse_stream([[0] * params.Wghts_Addr_per_PE, []])
