# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""VGG16-CIFAR blockers, step 2 (2026-12-06): every status-word field of every layer against its regmap width.

pack_registers masks each value to its field width without a word (generator.pack_registers), so a value that does not
fit reaches the RTL truncated and the layer is silently wrong. The guards of the mappers (check_*) cover the overflows
already known (#37 iact field, #29 weight buffer...); this script finds all of them, guarded or not.

For every Conv and Pooling layer of a model it builds the LayerParameters as the testbench does (capacity.py of
2026-12-05: same platform, last layer first, channel padding of layer 0), then calls the mapper's
write_working_parameters with the guards switched off and pack_registers replaced by a recorder, and compares every
recorded value with the field width of regmap.yaml for that configuration (generator.layout_registers).
Dense layers need a full weight stream (DenseMapper reads it before packing) and are skipped: the 2026-12-05 analysis
found them within limits.

  venv/bin/python doc/experiments/2026-12-06_vgg16_blockers/fields.py [model ...] > fields.txt
"""
import contextlib
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(ROOT, "doc", "experiments", "2026-12-05_vgg16_capacity"))
import capacity  # noqa: E402  (sets TF quiet, builds the models, sets the platform)

from open_eye import generator  # noqa: E402
from open_eye import layer_parameters as lp  # noqa: E402
from open_eye import channel_pad  # noqa: E402
from open_eye.conv_mapper import ConvMapper  # noqa: E402
from open_eye.pooling_mapper import PoolingMapper  # noqa: E402

REGMAP = os.path.join(ROOT, "test", "cocotb_fpga")
# Models that run bit-exact on the RTL today, as the reference: a field that overflows there too is harmless (unused
# by the RTL, or only its low bits matter). mnist_simple = the trained MNIST net of the repository (SimpleMNISTConvNet).
capacity.MODELS["mnist_simple"] = lambda: capacity.vgg([32, "M", 64, "M"], 28, 1, [10])

GUARDS = ("check_conv_geometry", "check_wght_sets", "check_full_passes", "check_wght_buffer", "check_iact_buffer",
          "check_pooling_geometry")


class Recorded(Exception):
    pass


def record_registers(mapper_cls, params, layer):
    """The register dict that mapper_cls.write_working_parameters packs for this layer (guards off)."""
    seen = {}

    def recorder(values, regmap_yaml_path=None):
        seen.update(values)
        raise Recorded()

    saved = {name: getattr(lp, name) for name in GUARDS}
    saved_pack = generator.pack_registers
    try:
        for name in GUARDS:
            setattr(lp, name, lambda *a, **k: None)
        generator.pack_registers = recorder
        with contextlib.redirect_stdout(io.StringIO()):
            mapper_cls.write_working_parameters(None, params, layer, 0)
    except Recorded:
        pass
    finally:
        for name, fn in saved.items():
            setattr(lp, name, fn)
        generator.pack_registers = saved_pack
    return seen


def widths():
    transmissions, _ = generator.layout_registers(REGMAP)
    return {reg["name"]: reg["width"] for regs in transmissions for reg in regs}


def analyse(model_name, mode=(1, 0)):
    layers = capacity.model_layers(model_name)
    quant = max([getattr(layer, "filters", 0) for layer in layers] + [getattr(layer, "units", 0) for layer in layers])
    params = capacity.params_for(mode, quant)
    width = widths()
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
        values = record_registers(cls, params, p)
        over = []
        for key, value in values.items():
            if key not in width or not isinstance(value, int) or value < 0:
                continue
            if value >= (1 << width[key]):
                over.append((key, value, width[key]))
        rows.append((n, name, p, over))
    return params, rows


def main(names):
    names = names or ["vgg16_cifar"]
    for model_name in names:
        params, rows = analyse(model_name)
        print(f"## {model_name} (mode (1,0), QUANT_AMOUNT {params.QUANT_AMOUNT})")
        print("| # | layer | size | overflowing fields (value > max of width) |")
        print("|---:|---|---|---|")
        fields = {}
        for n, name, p, over in rows:
            size = f"{p.iact_size_x}x{p.iact_size_y}x{p.channels}" + (f"->{p.filters}" if name != "Pooling" else "")
            text = ", ".join(f"`{k}` {v} > {(1 << w) - 1} ({w} bit)" for k, v, w in sorted(over)) or "-"
            print(f"| {n} | {name} | {size} | {text} |")
            for k, v, w in over:
                fields.setdefault(k, []).append(n)
        print()
        print("fields: " + "; ".join(f"{k} (layers {', '.join(map(str, v))})" for k, v in sorted(fields.items())))
        print()


if __name__ == "__main__":
    main(sys.argv[1:])
