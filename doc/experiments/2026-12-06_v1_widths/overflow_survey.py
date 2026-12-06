# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Step V1 (2026-12-06): which status fields overflow on the platforms the tests use, and does the overflow guard of
generator.pack_registers (check_register_overflow) let the harmless ones through?

The field survey of doc/experiments/2026-12-06_vgg16_blockers/fields.py ran on the MNIST platform only (CR 2 x CC 2).
Table 3 (CR 1..8 x CC 2, NUM_GLB_PSUM 2 / 4, NUM_GLB_WGHT 3 / 4) then tripped the new guard on two fields that never
overflow there: cluster_per_conv_cycle (CR 1: 4 clusters per cycle on 2 clusters) and psum_pagu_cs_limit_3
(CR 8, NUM_GLB_PSUM 4). Those configurations run bit-exact (Table 3 16/16), so the guard must accept them; this script
lists every overflow of every Conv / Pooling layer (fields.py's recorder: the mapper's write_working_parameters with
the capacity guards off and pack_registers replaced) on those platforms, with the verdict of the guard
(generator.overflowing_fields). Dense layers are skipped (their mapper needs the weight stream); the RTL runs cover
them: G1 of verify2.sh found iact_size_c and psum_size_x of test_dense_input (K 4096..8136) refused, both harmless on
a fully connected layer (generator._harmless_dense_size, verify3.sh). From the repository root:

  venv/bin/python doc/experiments/2026-12-06_v1_widths/overflow_survey.py > doc/experiments/2026-12-06_v1_widths/overflow_survey.txt
"""
import contextlib
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(ROOT, "doc", "experiments", "2026-12-06_vgg16_blockers"))
import fields  # noqa: E402  (capacity: TF quiet, models, platform; record_registers)
import capacity  # noqa: E402

import tensorflow as tf  # noqa: E402
from open_eye import generator  # noqa: E402
from open_eye import channel_pad  # noqa: E402
from open_eye.conv_mapper import ConvMapper  # noqa: E402
from open_eye.pooling_mapper import PoolingMapper  # noqa: E402

L = tf.keras.layers


def paper_mnist():
    """data_create PAPER_MNIST (Table 2 / 3 of the paper), without the Dense layers (skipped here)."""
    return [tf.keras.Input((28, 28, 1)), L.Conv2D(16, (3, 3), padding="same"), L.MaxPooling2D((2, 2), (2, 2)),
            L.Conv2D(32, (3, 3), padding="same"), L.MaxPooling2D((2, 2), (2, 2)), L.Conv2D(32, (3, 3), padding="same")]


def mnist_real():
    """data_create MNIST_REAL with 2 input channels (test_profile model_mnist_real_c2), without the FC layer."""
    return [tf.keras.Input((28, 28, 2)), L.Conv2D(32, (3, 3), padding="same"), L.MaxPooling2D((2, 2), (2, 2)),
            L.Conv2D(64, (3, 3), padding="same"), L.MaxPooling2D((2, 2), (2, 2)), L.Conv2D(64, (3, 3), padding="same")]


capacity.MODELS["paper_mnist"] = paper_mnist
capacity.MODELS["mnist_real_c2"] = mnist_real

# (name, platform overrides, QUANT_AMOUNT, models)
RUNS = [(f"table3_cr{cr}_x{x}_y{y}", {"CLUSTER_ROWS": str(cr), "CLUSTER_COLUMNS": "2", "NUM_GLB_PSUM": str(x),
                                      "NUM_GLB_WGHT": str(y)}, 32, ["paper_mnist"])
        for y in (3, 4) for x in (2, 4) for cr in (1, 2, 4, 8)]
RUNS += [("mnist_cr2_cc2", {}, 64, ["mnist_real_c2", "mnist_simple"]),
         ("cr1_cc2", {"CLUSTER_ROWS": "1"}, 64, ["mnist_simple"]),
         ("cr2_cc1", {"CLUSTER_COLUMNS": "1"}, 64, ["mnist_simple"]),
         ("cr1_cc1", {"CLUSTER_ROWS": "1", "CLUSTER_COLUMNS": "1"}, 64, ["mnist_simple"]),
         ("vgg16_cifar_cr2_cc2", {}, 512, ["vgg16_cifar"])]
BASE = dict(capacity.PLATFORM)


def survey(model_name, overrides, quant):
    capacity.PLATFORM.clear()
    capacity.PLATFORM.update(BASE, **overrides)
    layers = capacity.model_layers(model_name)
    params = capacity.params_for((1, 1), quant)
    built = capacity.build(layers, params)
    layers, padded = channel_pad.pad_first_layer(layers, built)
    if padded:
        built = capacity.build(layers, params)
        built[0].pad_channels = layers[0].pad_channels
    rows = []
    for n, p in enumerate(built):
        name = str(p.layer_name)
        cls = ConvMapper if "Conv" in name else PoolingMapper if name == "Pooling" else None
        if cls is None:
            continue
        values = fields.record_registers(cls, params, p)
        with contextlib.redirect_stdout(io.StringIO()):
            transmissions, _ = generator.layout_registers(fields.REGMAP)
        over = generator.overflowing_fields(values, transmissions)
        rows.append((n, name, p, over, values))
    return rows


def main():
    blocked_total = 0
    for run, overrides, quant, models in RUNS:
        for model_name in models:
            rows = survey(model_name, overrides, quant)
            print(f"## {run}: {model_name} (QUANT_AMOUNT {quant})")
            print("| # | layer | overflowing fields: value > max (width) -> guard | psum_pagu_cs_inc_0..3 |")
            print("|---:|---|---|---|")
            for n, name, p, over, values in rows:
                text = ", ".join(f"`{k}` {v} > {(1 << w) - 1} ({w}) -> {'ok' if ok else '**ERROR**'}"
                                 for k, v, w, ok in over) or "-"
                incs = "/".join(str(values.get(f"psum_pagu_cs_inc_{i}", "?")) for i in range(4))
                print(f"| {n} | {name} | {text} | {incs} |")
                blocked_total += sum(1 for *_, ok in over if not ok)
            print()
    print(f"fields the guard refuses: {blocked_total} (expected: only the VGG16 layers that do not fit, B1-B4)")


if __name__ == "__main__":
    main()
