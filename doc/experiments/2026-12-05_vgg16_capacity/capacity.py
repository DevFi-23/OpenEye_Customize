# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Step 1 of the VGG16-CIFAR plan (2026-12-05): which layers of a model the toolchain accepts on the MNIST platform,
without simulating anything.

For every layer it builds the LayerParameters the testbench builds (OpenEye_FPGA_tb.build_layer_parameters, last layer
first) and runs every check the mappers run before they make a stream (ConvMapper: check_conv_geometry,
check_wght_sets, check_full_passes, check_dense_wght_slots, check_wght_buffer, check_iact_buffer; PoolingMapper:
check_pooling_geometry; DenseMapper: check_dense_input, check_wght_buffer), each on its own so that one layer lists
all of its blockers, in the three build modes (IACT_SPARSITY_EN, WGHT_SPARSITY_EN) = (1,1), (1,0), (0,0).

Platform = the MNIST / baseline platform of test_profile.py: CLUSTER_ROWS 2, CLUSTER_COLUMNS 2, NUM_GLB_IACT 1,
NUM_GLB_PSUM 4, NUM_GLB_WGHT 3, BRANCHES 1, BUFFER_WIDTH 12, DMA 64, psum 20, RAM_CELLS 32, QUANT_AMOUNT = largest
filter count of the model.

Usage: venv/bin/python doc/experiments/2026-12-05_vgg16_capacity/capacity.py [model ...] > result.txt
"""
import contextlib
import io
import json
import logging
import math
import os
import sys

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")

PLATFORM = {"CLUSTER_ROWS": "2", "CLUSTER_COLUMNS": "2", "NUM_GLB_IACT": "1", "NUM_GLB_PSUM": "4",
            "NUM_GLB_WGHT": "3", "DATA_PSUM_BITWIDTH": "20", "TRANS_WORDS": "8", "BRANCHES": "1",
            "BUFFER_WIDTH": "12", "DMA_BITWIDTH": "64", "RAM_CELLS": "32", "STRIDE_ENABLED": "1"}
MODES = [(1, 1), (1, 0), (0, 0)]

import tensorflow as tf  # noqa: E402

logging.disable(logging.WARNING)

from open_eye import layer_parameters as lp  # noqa: E402
from open_eye import open_eye_parameters as oep  # noqa: E402
from open_eye import channel_pad  # noqa: E402

L = tf.keras.layers


def conv(f):
    return L.Conv2D(f, (3, 3), padding="same", activation="relu")


def pool():
    return L.MaxPooling2D((2, 2), strides=(2, 2), padding="valid")


def vgg(cfg, size, channels, dense):
    layers = [tf.keras.Input((size, size, channels))]
    for item in cfg:
        layers.append(pool() if item == "M" else conv(item))
    layers.append(L.Flatten())
    for units in dense:
        layers.append(L.Dense(units, activation="relu" if units != dense[-1] else None))
    return layers


VGG16 = [64, 64, "M", 128, 128, "M", 256, 256, 256, "M", 512, 512, 512, "M", 512, 512, 512, "M"]
VGG11 = [64, "M", 128, "M", 256, 256, "M", 512, 512, "M", 512, 512, "M"]

def plain(blocks, stride_down, size=32, channels=3, classes=10):
    """ResNet-CIFAR topology (He et al. 2016, 6n+2 layers) without the shortcut additions, which OpenEye cannot
    compute: a first conv 16, then 2n convs per stage (n blocks of 2) at 16 / 32 / 64 filters; the first conv of
    stages 2 and 3 halves the size (stride 2 with PyTorch's padding 1, or a 2 x 2 max pool before it with
    stride_down=False). The global average pool of the original is replaced by Dense on the flattened 8 x 8 x 64 map
    (no average pooling in OpenEye)."""
    layers = [tf.keras.Input((size, size, channels)), conv(16)]
    for stage, filters in enumerate((16, 32, 64)):
        for i in range(2 * blocks):
            if stage and i == 0:
                if stride_down:
                    layers.append(L.Conv2D(filters, (3, 3), strides=(2, 2), padding="same", activation="relu"))
                    continue
                layers.append(pool())
            layers.append(conv(filters))
    layers.append(L.Flatten())
    layers.append(L.Dense(classes))
    return layers


MODELS = {
    # VGG16 for CIFAR-10 (the usual pytorch-cifar version): 13 conv 3 x 3, 5 pools 32 -> 1, Dense 512 -> 10
    "vgg16_cifar": lambda: vgg(VGG16, 32, 3, [10]),
    # the same with the classifier of the original paper scaled to CIFAR (512 -> 512 -> 512 -> 10)
    "vgg16_cifar_fc3": lambda: vgg(VGG16, 32, 3, [512, 512, 10]),
    # VGG16 with the last two pools removed (pools only at 32, 16, 8 wide: avoids bug #27)
    "vgg16_cifar_3pool": lambda: vgg([64, 64, "M", 128, 128, "M", 256, 256, 256, "M", 512, 512, 512, 512, 512, 512],
                                     32, 3, [10]),
    # VGG11 for CIFAR-10
    "vgg11_cifar": lambda: vgg(VGG11, 32, 3, [10]),
    # VGG-style net with channel halved (32..256): smaller, same depth as VGG16
    "vgg16_cifar_half": lambda: vgg([c // 2 if c != "M" else c for c in VGG16], 32, 3, [10]),
    # ResNet-20 / 32 / 56 topology without shortcuts (plain-20 / -32 / -56), stride-2 downsampling
    "plain20_cifar": lambda: plain(3, True),
    "plain20_cifar_pool": lambda: plain(3, False),
    "plain32_cifar": lambda: plain(5, True),
    "plain56_cifar": lambda: plain(9, True),
    # small VGG for CIFAR with pools at 32, 16, 8 only
    "vgg8_cifar_narrow": lambda: vgg([32, 32, "M", 64, 64, "M", 64, 64, "M"], 32, 3, [10]),
    # VGG16 with 64 filters at most (32..64), 3 pools: fits the MNIST QUANT_AMOUNT 64
    "vgg16_cifar_narrow": lambda: vgg([32, 32, "M", 64, 64, "M", 64, 64, 64, "M", 64, 64, 64, 64, 64, 64], 32, 3, [10]),
}


def model_layers(name):
    tf.keras.utils.set_random_seed(3)
    # the testbench drops Flatten (OpenEye_FPGA_tb.truncate_model)
    layers = [layer for layer in tf.keras.models.Sequential(MODELS[name]()).layers
              if not isinstance(layer, L.Flatten)]
    for layer in layers:
        # a stride-2 conv as PyTorch / ONNX gives it (padding 1 on every side, onnx2model padding_pads), not
        # TensorFlow's "same", which pads [0, 0, 1, 1] on an even input and is refused (bug #42)
        if isinstance(layer, L.Conv2D) and tuple(layer.strides) == (2, 2):
            layer.padding_pads = [1, 1, 1, 1]
    return layers


def params_for(mode, quant_amount):
    for key, value in PLATFORM.items():
        os.environ[key] = value
    os.environ["QUANT_AMOUNT"] = str(quant_amount)
    os.environ.pop("SPARSITY_EN", None)
    os.environ["IACT_SPARSITY_EN"], os.environ["WGHT_SPARSITY_EN"] = str(mode[0]), str(mode[1])
    return oep.get_oep(1)


def build(layers, params):
    out = [0] * len(layers)
    for n, layer in reversed(list(enumerate(layers))):
        out[len(layers) - n - 1] = lp.LayerParameters(out, layer, params, n, len(layers))
    return list(reversed(out))


def run_check(fn, *args):
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            fn(*args)
        return None
    except Exception as exc:  # noqa: BLE001 - the message is the result
        return "%s: %s" % (type(exc).__name__, exc)


def dense_wght_words(p, params):
    """DMA words of a Dense layer's weight stream as DenseMapper checks them (len(get_wght_stream()), random weights
    without zeros): LayerParameters.trans_cycles_wght of a Dense layer is an older formula, 3.6 to 6 times too large
    (Dense 3136 -> 10, mode (1,0): 28,512 against 4,752 streamed and measured)."""
    if not hasattr(p, "_dense_words"):
        import numpy as np
        from open_eye.dense_mapper import DenseWghtStreamMapper
        rng = np.random.default_rng(3)
        w = rng.integers(1, 63, size=(p.filters, p.iact_size_x)).tolist()
        with contextlib.redirect_stdout(io.StringIO()):
            p._dense_words = len(DenseWghtStreamMapper(params, p, 0, w, 0).get_wght_stream())
    return p._dense_words


def layer_checks(p, params):
    name = str(p.layer_name)
    if "Pooling" in name:
        return {"pooling_geometry": run_check(lp.check_pooling_geometry, p)}
    if "Dense" in name:
        return {"dense_input": run_check(lp.check_dense_input, p, params),
                "wght_buffer (#29)": run_check(lp.check_wght_buffer, params, dense_wght_words(p, params), name)}
    if "Conv" in name:
        return {"conv_geometry": run_check(lp.check_conv_geometry, p, params),
                "wght_sets (#39b)": run_check(lp.check_wght_sets, p),
                "full_passes (#40)": run_check(lp.check_full_passes, p),
                "dense_wght_slots (#48)": run_check(lp.check_dense_wght_slots, p, params),
                "wght_buffer (#29)": run_check(lp.check_wght_buffer, params, p.trans_cycles_wght, name),
                "iact_buffer (#37)": run_check(lp.check_iact_buffer, p)}
    return {}


def describe(p, params):
    name = str(p.layer_name)
    out = {"name": name}
    for key in ("iact_size_x", "iact_size_y", "channels", "filters", "used_channels", "used_psum_per_PE",
                "used_iact_per_PE", "used_wght_per_PE", "needed_wght_cycles", "iact_transmissions_pe",
                "needed_wght_transmissions", "different_kernels_per_calculation", "needed_total_transmissions",
                "trans_cycles_wght", "trans_cycles_iact", "iact_buffer_words_per_write", "bias_per_filter"):
        value = getattr(p, key, None)
        if isinstance(value, (int, float, str)) or value is None:
            out[key] = value
    if "Conv" in name:
        k = p.kernel_size[0] * p.kernel_size[1]
        out["macs"] = p.iact_size_x * p.iact_size_y * p.channels * p.filters * k
        out["weights"] = p.channels * p.filters * k
        out["wght_rows"] = lp.wght_buffer_rows(params, p.trans_cycles_wght)
    elif "Dense" in name:
        out["macs"] = out["weights"] = p.iact_size_x * p.filters
        out["trans_cycles_wght"] = dense_wght_words(p, params)
        out["wght_rows"] = lp.wght_buffer_rows(params, out["trans_cycles_wght"])
    return out


def analyse(model_name):
    layers = model_layers(model_name)
    quant = max([getattr(layer, "filters", 0) or getattr(layer, "units", 0) for layer in layers] + [32])
    result = {"model": model_name, "quant_amount": quant, "modes": {}}
    for mode in MODES:
        params = params_for(mode, quant)
        entry = {"build_error": None, "layers": []}
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                ps = build(layers, params)
                padded_layers, padded = channel_pad.pad_first_layer(layers, ps)
                if padded:
                    ps = build(padded_layers, params)
                    ps[0].pad_channels = padded_layers[0].pad_channels
        except Exception as exc:  # noqa: BLE001
            entry["build_error"] = "%s: %s" % (type(exc).__name__, exc)
            result["modes"]["%d%d" % mode] = entry
            continue
        for p in ps:
            if "Flatten" in str(p.layer_name):
                continue
            item = describe(p, params)
            item["checks"] = {k: v for k, v in layer_checks(p, params).items()}
            entry["layers"].append(item)
        result["modes"]["%d%d" % mode] = entry
    return result


def main(names):
    results = [analyse(name) for name in names]
    for r in results:
        print("=" * 100)
        print("%s  (QUANT_AMOUNT %d)" % (r["model"], r["quant_amount"]))
        for mode, entry in r["modes"].items():
            print("-- mode (%s,%s)" % (mode[0], mode[1]))
            if entry["build_error"]:
                print("   BUILD ERROR", entry["build_error"])
                continue
            for item in entry["layers"]:
                fails = {k: v for k, v in item["checks"].items() if v}
                shape = "%sx%sx%s->%s" % (item.get("iact_size_x"), item.get("iact_size_y"), item.get("channels"),
                                          item.get("filters"))
                extra = ""
                if "macs" in item:
                    extra = " macs=%d wpass=%s batches=%s sets=%s psum/PE=%s wght/PE=%s rows=%s iactwords=%s" % (
                        item["macs"], item.get("needed_wght_cycles"), item.get("iact_transmissions_pe"),
                        item.get("needed_wght_transmissions"), item.get("used_psum_per_PE"),
                        item.get("used_wght_per_PE"), item.get("wght_rows"), item.get("iact_buffer_words_per_write"))
                print("   %-28s %-18s %s%s" % (item["name"], shape, "OK " if not fails else "BLOCKED", extra))
                for k, v in fails.items():
                    print("        - %s: %s" % (k, v[:400]))
    out = os.path.join(os.path.dirname(__file__), "capacity.json")
    with open(out, "w") as f:
        json.dump(results, f, indent=1)


if __name__ == "__main__":
    main(sys.argv[1:] or list(MODELS))
