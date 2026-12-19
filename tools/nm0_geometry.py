#!/usr/bin/env python3
# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Column geometry of the N:M0 weight rule: which filters share a weight column of a PE on the build of the model runs
(plan doc/experiments/2026-12-17_nm0_proposal/plan.md, step P0.1; report doc/reports/2026-12-17_DeXuat_NM0, section 6.1).

A PE's weight block holds one column per iact position of the PE (input channel c, kernel column kx, at the PE's kernel
row ky), and a column holds the weights of the M0 = used_psum_per_PE filters of the pass
(wght_stream_mapper.ConvWghtStreamMapper.write_dense_wght_data_storage):

    filter f = p * M0 * K + j * K + o

p the pass (needed_wght_cycles of them), o in [0, K) the cluster group (K = different_kernels_per_calculation: the
clusters of a pass take K interleaved filter groups), j in [0, M0) the position in the column. The column of f is
(group (p, o), c, ky, kx); its last position, j = M0 - 1, is the one whose zero costs an end-of-column entry. The
geometry depends on the architecture and the build only, not on the weights. test/test_nm0_groups.py checks the
formula against the mapper weight by weight for every conv of VGG16-narrow, and that the toolchain keeps the filter
order of the PyTorch model (DRAM weights[c][f][column][row] = the int8 of torch weight[f][c][row][column]).

Usage, from the repository root (about 30 s, needs TensorFlow / onnx / onnxruntime; CIFAR-10 for the calibration):
  venv/bin/python tools/nm0_geometry.py doc/demo_notebooks/cifar10_vgg16_narrow_model.pth \\
      --out doc/experiments/2026-12-19_nm0_p0/geometry_base.json
Builds the model as doc/experiments/2026-12-08_vgg16_narrow/eval_int8.py does (trained_models.load_trained,
onnx2model.get_model calibrated on OPENEYE_CALIBRATION_IMAGES training images (default 200),
test_onnx_model_flow.build_layers with the channel padding of layer 0) on test_onnx_model_flow.PLATFORM, in the sparsity
mode of the environment (IACT_SPARSITY_EN / WGHT_SPARSITY_EN, default (1, 1)), and writes the platform and, per conv
layer: conv (0 ...), layer (hardware layer), filters, channels (the model's; hw_channels with the padding), K, M0,
passes, sets (needed_wght_transmissions), used_iact_per_PE, column_words (dense words of a column), full_passes.
models/train_cifar.py --nm0-geometry reads the file, so training needs neither TensorFlow nor onnx.
"""

import argparse
import contextlib
import json
import math
import os
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FORMULA = "f = p * M0 * K + j * K + o"


def _paths():
    for sub in ("test", "models"):
        path = os.path.join(REPO, sub)
        if path not in sys.path:
            sys.path.insert(0, path)


def platform():
    """The platform of the model runs (test_onnx_model_flow.PLATFORM: 2 x 2 clusters, 4 x 3 PEs, QUANT_AMOUNT 64)."""
    _paths()
    import test_onnx_model_flow as flow
    return dict(flow.PLATFORM)


@contextlib.contextmanager
def platform_env(values=None):
    """The platform's environment variables (OpenEyeParameters reads them) for the duration, restored afterwards."""
    values = platform() if values is None else values
    saved = {key: os.environ.get(key) for key in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def build_layers(net, calibration):
    """(hardware model, LayerParameters, OpenEyeParameters) of a PyTorch network, as eval_int8.build builds them, on
    the platform of the model runs; onnx2model writes its .onnx files into a temporary directory."""
    _paths()
    import test_onnx_model_flow as flow
    from open_eye import onnx2model as o2m
    from open_eye import open_eye_parameters as oep
    cwd = os.getcwd()
    with platform_env(), tempfile.TemporaryDirectory(prefix="nm0_geometry_") as work:
        os.chdir(work)
        try:
            model = o2m.get_model(net, calibration)
            params = oep.get_oep(1)
            model, lps = flow.build_layers(model, params)
        finally:
            os.chdir(cwd)
    return model, lps, params


def build_checkpoint(checkpoint):
    """build_layers of a trained checkpoint (trained_models.load_trained), calibrated as eval_int8.py and the
    testbench (OPENEYE_CALIBRATION_IMAGES training images, default 200). Returns (net, checkpoint dict, model, lps,
    params)."""
    _paths()
    os.environ.setdefault("CUDA_VISIBLE_DEVICES", "-1")
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
    from open_eye import data_create
    from trained_models import load_trained
    net, ckpt, dataset = load_trained(checkpoint)
    calibration, _ = data_create.dataset_images(
        dataset, "train", range(int(os.environ.get("OPENEYE_CALIBRATION_IMAGES", "200"))))
    model, lps, params = build_layers(net, calibration)
    return net, ckpt, model, lps, params


def conv_geometry(model, lps, params):
    """One entry per Convolution2D layer, in order (conv index 0 ...)."""
    out = []
    for n, p in enumerate(lps):
        if str(p.layer_name) != "Convolution2D":
            continue
        K, M0, F = p.different_kernels_per_calculation, p.used_psum_per_PE, p.filters
        hw_channels = p.input_shape[3]
        out.append({"conv": len(out), "layer": n, "filters": F,
                    "channels": hw_channels - getattr(model[n], "pad_channels", 0), "hw_channels": hw_channels,
                    "kernel": list(p.kernel_size), "K": K, "M0": M0, "passes": p.needed_wght_cycles,
                    "sets": p.needed_wght_transmissions, "iact_transmissions_pe": p.iact_transmissions_pe,
                    "used_iact_per_PE": p.used_iact_per_PE,
                    "column_words": math.ceil(M0 / params.PARALLEL_MACS),
                    "full_passes": F % (M0 * K) == 0})
    return out


def column_slot(f, K, M0):
    """(p, o, j) of filter f: pass, cluster group, position in the column."""
    p, r = divmod(f, M0 * K)
    j, o = divmod(r, K)
    return p, o, j


def column_filters(p, o, K, M0):
    """The filters of the columns of group (p, o), position 0 ... M0 - 1."""
    return [p * M0 * K + j * K + o for j in range(M0)]


def geometry_record(checkpoint_name, arch, model, lps, params):
    """The JSON written by this tool."""
    return {"tool": "tools/nm0_geometry.py", "checkpoint": checkpoint_name, "arch": arch,
            "platform": platform(),
            "sparsity": {"IACT_SPARSITY_EN": params.IACT_SPARSITY_EN, "WGHT_SPARSITY_EN": params.WGHT_SPARSITY_EN},
            "parallel_macs": params.PARALLEL_MACS, "formula": FORMULA,
            "column": "(group (p, o), input channel c, kernel row ky, kernel column kx); last position j = M0 - 1",
            "dram_layout": "weights[c][f][kernel column][kernel row] = int8 of torch weight[f][c][kernel row][kernel column]",
            "convs": conv_geometry(model, lps, params)}


def main(argv=None):
    parser = argparse.ArgumentParser(description="N:M0 column geometry (K, M0 per conv) of a trained checkpoint")
    parser.add_argument("checkpoint", help="models/train_cifar.py checkpoint (.pth)")
    parser.add_argument("--out", help="JSON file (default: print it)")
    args = parser.parse_args(argv)
    _net, ckpt, model, lps, params = build_checkpoint(os.path.abspath(args.checkpoint))
    record = geometry_record(os.path.basename(args.checkpoint), ckpt.get("arch"), model, lps, params)
    print(f"{'conv':>4} {'layer':>5} {'filters':>7} {'channels':>8} {'K':>2} {'M0':>3} {'passes':>6} {'sets':>5} "
          f"{'iacts/PE':>8} {'full':>5}")
    for g in record["convs"]:
        print(f"{g['conv']:>4} {g['layer']:>5} {g['filters']:>7} {g['channels']:>8} {g['K']:>2} {g['M0']:>3} "
              f"{g['passes']:>6} {g['sets']:>5} {g['used_iact_per_PE']:>8} {str(g['full_passes']):>5}")
    text = json.dumps(record, indent=1)
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w") as f:
            f.write(text + "\n")
        print(f"written {args.out}")
    else:
        print(text)


if __name__ == "__main__":
    main()
