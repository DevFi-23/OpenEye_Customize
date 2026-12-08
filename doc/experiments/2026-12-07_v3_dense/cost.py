# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""V3 option costs for VGG16-CIFAR (1,0), MNIST platform: R1a (refill per position), R1b (channel-group repetitions)."""
import os, sys, math
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "2026-12-06_vgg16_blockers"))
import fields
from open_eye.conv_mapper import ConvMapper
from open_eye import channel_pad
layers = fields.capacity.model_layers("vgg16_cifar")
params = fields.capacity.params_for((1, 0), 512)
built = fields.capacity.build(layers, params)
layers, padded = channel_pad.pad_first_layer(layers, built)
if padded:
    built = fields.capacity.build(layers, params); built[0].pad_channels = layers[0].pad_channels
CAP = 1 << params.BUFFER_WIDTH_WGHT
tot = dict(once=0, r1a=0, conv_extra=0, reps=0, layers=0, mac=0)
print("| # | size | W | C | P | R | rows | chunks (R1a) | DMA once | DMA R1a | C' (R1b) | reps | conv cycles/rep | extra conv (R1b) |")
for n, p in enumerate(built):
    if "Conv" not in str(p.layer_name):
        continue
    v = fields.record_registers(ConvMapper, params, p)
    W, C, N, R, T = v["needed_wght_cycles"], v["iact_channel_max_cycles"], v["needed_cycles"], v["used_wght_per_PE"], v["trans_cycles_wght"]
    P = N // (W * C); rows = W * C * R
    chunks = math.ceil(rows / CAP)
    r1a = T if chunks == 1 else P * T
    cp = max(d for d in range(1, C + 1) if C % d == 0 and W * d * R <= CAP)
    reps = C // cp
    conv = v["iact_glb_writing_cycles"]
    extra = (reps - 1) * conv
    tot["once"] += T; tot["r1a"] += r1a; tot["conv_extra"] += extra; tot["reps"] += reps; tot["layers"] += 1
    tot["mac"] += p.iact_size_x * p.iact_size_y * p.channels * p.filters * 9
    print(f"| {n} | {p.iact_size_x}x{p.iact_size_y}x{p.channels}->{p.filters} | {W} | {C} | {P} | {R} | {rows} | {chunks} | {T} | {r1a} | {cp} | {reps} | {conv} | {extra} |")
print(tot)
base = tot["mac"] / 38 + tot["once"]
print(f"conv MAC {tot['mac']/1e6:.1f} M; est cycles today-formula (MAC/38 + wght DMA) {base/1e6:.2f} M; "
      f"R1a +{(tot['r1a']-tot['once'])/1e6:.2f} M ({(tot['r1a']-tot['once'])/base*100:.0f} %); "
      f"R1b conversion +{tot['conv_extra']/1e6:.2f} M ({tot['conv_extra']/base*100:.1f} %), reps {tot['reps']} for {tot['layers']} conv")
