#!/usr/bin/env python3
# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Facts about weight columns and blocks used by the weekly report of 2026-12-25 (sections 4.1, 4.2 and 4.5).

  shapes  filters per column (used_psum_per_PE), filter groups per pass and passes of small layers, as the toolchain
          computes them (tools/nm0_geometry.build_layers on the platform of the model runs)
  blocks  words the encoded weights of every PE take in layers L3 and L10 (conv_wght_encoding.encoded_words on the int8
          weights): original model, 50 %, 25 % and 80 % zeros at free positions. 4 consecutive channels per PE, as
          analysis.py of 2026-12-17; the longest blocks equal those of the RTL runs (2026-12-21_nm0_p1/p15_rtl/*.blocks.txt)

Usage, from the repository root (about 30 s; the checkpoints are not in git):
  venv/bin/python doc/experiments/2026-12-25_weight_columns/measure.py
Writes facts.json next to this file.
"""

import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
SHAPES = [(8, 3, 16), (12, 3, 16), (16, 3, 16), (24, 3, 16), (32, 3, 16), (64, 3, 16), (32, 3, 4), (64, 3, 4),
          (32, 5, 16), (32, 1, 16)]                                   # filters, kernel, image width
MODELS = {"base": "cifar10_vgg16_narrow_model.pth", "nm50_ft": "vgg16_narrow_nm0/nm50_ft.pth",
          "nm25_sr": "vgg16_narrow_nm0/nm25_sr.pth", "w80_ft": "vgg16_narrow_sparsity/w80_ft.pth"}


def shape(filters, kernel, image):
    """One layer shape, run in a process of its own (TensorFlow, environment variables of the platform)."""
    os.environ.update(CUDA_VISIBLE_DEVICES="-1", TF_CPP_MIN_LOG_LEVEL="3")
    sys.path[:0] = [os.path.join(REPO, p) for p in ("tools", "src", "test/cocotb_fpga", "test")]
    import torch
    import torch.nn as nn
    import nm0_geometry
    torch.manual_seed(0)
    net = nn.Sequential(nn.Conv2d(4, 32, 3, padding=1), nn.ReLU(), nn.Conv2d(32, filters, kernel, padding=kernel // 2),
                        nn.ReLU(), nn.Flatten(), nn.Linear(filters * image * image, 10)).eval()
    calibration = np.random.default_rng(0).random((8, 4, image, image), dtype=np.float32)
    c = nm0_geometry.conv_geometry(*nm0_geometry.build_layers(net, calibration))[1]
    print("FACT " + json.dumps({"filters": filters, "kernel": kernel, "image": image, "M0": c["M0"], "K": c["K"],
                                "columns": c["used_iact_per_PE"], "passes": c["passes"]}))


def shapes():
    def run(s):
        r = subprocess.run([sys.executable, "-B", os.path.abspath(__file__), "shape", *map(str, s)], cwd=REPO,
                           capture_output=True, text=True, timeout=300)
        line = [x for x in r.stdout.splitlines() if x.startswith("FACT ")]
        if not line:
            raise RuntimeError(f"{s}: {r.stderr[-800:]}")
        return json.loads(line[0][5:])
    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(run, SHAPES))


def blocks():
    sys.path.insert(0, os.path.join(REPO, "src"))
    import torch
    from open_eye import conv_wght_encoding as cwe
    with open(os.path.join(REPO, "doc/experiments/2026-12-19_nm0_p0/geometry_base.json")) as f:
        geometry = {g["layer"]: g for g in json.load(f)["convs"]}
    out = {}
    for name, path in MODELS.items():
        sd = torch.load(os.path.join(REPO, "doc/demo_notebooks", path), map_location="cpu", weights_only=False)
        convs = [v.numpy() for v in sd.get("model_state_dict", sd).values() if hasattr(v, "dim") and v.dim() == 4]
        text = open(os.path.join(REPO, f"doc/experiments/2026-12-21_nm0_p1/p15_rtl/{name}_on_0.blocks.txt")).read()
        rtl = {int(a): int(b) for a, b in re.findall(r"layer (\d+): weight block (\d+) of", text)}
        out[name] = {}
        for layer in (3, 10):
            g = geometry[layer]
            w, K, M0 = convs[g["conv"]], g["K"], g["M0"]
            q = np.clip(np.round(w / np.abs(w).max() * 127), -127, 127).astype(int)
            col = np.moveaxis(q.reshape(-1, M0, K, *w.shape[1:]), 1, -1).reshape(-1, *w.shape[1:], M0)
            words = sorted(cwe.encoded_words([col[n, c, ky, kx].tolist() for c in range(c0, c0 + 4)
                                              for kx in range(col.shape[3])], 2)
                           for n in range(col.shape[0]) for ky in range(col.shape[2]) for c0 in range(0, col.shape[1], 4))
            assert words[-1] == rtl[layer], (name, layer, words[-1], rtl[layer])
            out[name][str(layer)] = words
    return out


if __name__ == "__main__":
    if sys.argv[1:2] == ["shape"]:
        shape(*map(int, sys.argv[2:5]))
    else:
        facts = {"shapes": shapes(), "blocks": blocks()}
        with open(os.path.join(HERE, "facts.json"), "w") as f:
            json.dump(facts, f, indent=1)
        for s in facts["shapes"]:
            print(s)
        for m, v in facts["blocks"].items():
            print(m, {k: (len(x), min(x), round(sum(x) / len(x), 1), max(x)) for k, x in v.items()})
