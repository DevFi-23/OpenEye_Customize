# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Per-layer weight loop counts (read only): passes W (needed_wght_cycles), channel batches C (iact_channel_max_cycles),
deliveries N (needed_cycles), positions P = N / (W*C), rows per pass R (used_wght_per_PE), buffer rows W*C*R."""
import os, sys, math
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(ROOT, "doc/experiments/2026-12-06_vgg16_blockers"))
import fields  # noqa
from open_eye.conv_mapper import ConvMapper
from open_eye import layer_parameters as lp
from open_eye import channel_pad

for model in sys.argv[1:] or ["vgg16_cifar"]:
    layers = fields.capacity.model_layers(model)
    quant = max([getattr(l, "filters", 0) for l in layers] + [getattr(l, "units", 0) for l in layers])
    params = fields.capacity.params_for((1, 0), quant)
    built = fields.capacity.build(layers, params)
    layers, padded = channel_pad.pad_first_layer(layers, built)
    if padded:
        built = fields.capacity.build(layers, params)
        built[0].pad_channels = layers[0].pad_channels
    print(f"## {model}  BUFFER_WIDTH_WGHT={params.BUFFER_WIDTH_WGHT} rows={1<<params.BUFFER_WIDTH_WGHT}")
    print("| # | size | W | C | N | P=N/(W*C) | R rows/pass | passes W*C | rows W*C*R | trans_cycles_wght | sets |")
    for n, p in enumerate(built):
        if "Conv" not in str(p.layer_name):
            continue
        v = fields.record_registers(ConvMapper, params, p)
        W, C, N, R = v["needed_wght_cycles"], v["iact_channel_max_cycles"], v["needed_cycles"], v["used_wght_per_PE"]
        print(f"| {n} | {p.iact_size_x}x{p.iact_size_y}x{p.channels}->{p.filters} | {W} | {C} | {N} | {N/(W*C):.2f} | {R} | {W*C} | {W*C*R} | {v['trans_cycles_wght']} | {p.needed_wght_transmissions} |")
    print()
