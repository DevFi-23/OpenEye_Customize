# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""models_check.py: the toolchain guards (LayerParameters checks of doc/experiments/2026-12-05_vgg16_capacity/
capacity.py) on LeNet-5 variants and VGG16-narrow, mode (1,0), the capacity study's platform (2 x 2 clusters, 64-bit
DMA). Python only, no simulation. 2026-12-07: answer to "LeNet-5 or VGG16-narrow instead of VGG16?".
From the repository root:  venv/bin/python doc/experiments/2026-12-07_d1_fc_check/models_check.py"""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "2026-12-05_vgg16_capacity"))
import capacity as cap
L = cap.L
cap.lp.check_dense_wght_slots = lambda *a, **k: None  # #48 guard removed 2026-12-05 (runtime sparsity)

def lenet(kernel, padding, pool, act, filters=(6, 16), dense=(120, 84, 10), size=32):
    P = L.AveragePooling2D if pool == "avg" else L.MaxPooling2D
    layers = [cap.tf.keras.Input((size, size, 1))]
    layers += [L.Conv2D(filters[0], (kernel, kernel), padding=padding, activation=act), P((2, 2), strides=(2, 2)),
               L.Conv2D(filters[1], (kernel, kernel), padding=padding, activation=act), P((2, 2), strides=(2, 2)),
               L.Flatten()]
    layers += [L.Dense(u, activation=act if u != dense[-1] else None) for u in dense]
    return layers

cap.MODELS.update({
    "lenet5_classic (32x32, 5x5 valid, avgpool, tanh, 6/16)": lambda: lenet(5, "valid", "avg", "tanh"),
    "lenet5_same (28x28, 5x5 same, maxpool, relu, 6/16)": lambda: lenet(5, "same", "max", "relu", size=28),
    "lenet5_3x3 (28x28, 3x3 same, maxpool, relu, 8/16)": lambda: lenet(3, "same", "max", "relu", (8, 16), size=28),
    "lenet5_3x3_16_32 (28x28, 3x3 same, maxpool, relu, 16/32)": lambda: lenet(3, "same", "max", "relu", (16, 32), size=28),
})
names = [n for n in cap.MODELS if n.startswith("lenet5")] + ["vgg16_cifar_narrow"]
for name in names:
    r = cap.analyse(name)
    e = r["modes"]["10"]
    print(f"## {name}: QUANT_AMOUNT {r['quant_amount']}")
    if e["build_error"]:
        print("  BUILD ERROR:", e["build_error"][:300]); continue
    bad = 0
    for i, l in enumerate(e["layers"]):
        fails = {k: v for k, v in l["checks"].items() if v}
        size = f"{l.get('iact_size_x')}x{l.get('iact_size_y')}x{l.get('channels')}->{l.get('filters')}"
        if fails:
            bad += 1
            for k, v in fails.items():
                print(f"  layer {i} {l['name']} {size}: {k}: {v[:230]}")
    print(f"  blocked layers: {bad} of {len(e['layers'])}; max weight rows {max([l.get('wght_rows', 0) or 0 for l in e['layers']])}")
