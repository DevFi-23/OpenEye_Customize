# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Measurements behind the N:M0 proposal (column-bounded weight sparsity), report doc/reports/2026-12-17_DeXuat_NM0.

Read-only on the project: it builds the LayerParameters the testbench builds (through
doc/experiments/2026-12-05_vgg16_capacity/capacity.py), runs the repository's CSC weight encoder
(src/open_eye/conv_wght_encoding.column_entries, the format hdl/data_pipeline_wght.v decodes) and reads the VGG16-narrow
checkpoints (gitignored, local: doc/demo_notebooks/cifar10_vgg16_narrow_model.pth and vgg16_narrow_sparsity/*.pth).

The column rule: a weight column of a PE (one activation position, the M0 filters of the pass) fits W data words of
two entries {value 8 bit, overhead 4 bit} if  nonzeros + (1 if its last position is 0) <= 2W  (M0 <= 16: no run of
more than 15 zeros). Section "rule" checks it exhaustively against the encoder.

    venv/bin/python doc/experiments/2026-12-17_nm0_proposal/analysis.py      (about 5 minutes, needs TensorFlow + torch)
Output: analysis.json next to this script (read by tools/report/make_nm0_proposal_2026-12-17.py).
"""
import contextlib
import io
import itertools
import json
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
os.chdir(REPO)
sys.path.insert(0, os.path.join(REPO, "src"))
sys.path.insert(0, os.path.join(REPO, "doc", "experiments", "2026-12-05_vgg16_capacity"))

import numpy as np  # noqa: E402
import torch  # noqa: E402
from open_eye.conv_wght_encoding import column_entries  # noqa: E402
import capacity as cap  # noqa: E402

BASE_CKPT = "doc/demo_notebooks/cifar10_vgg16_narrow_model.pth"
VARIANTS = "doc/demo_notebooks/vgg16_narrow_sparsity"
PROFILE = "doc/experiments/2026-12-08_vgg16_narrow/trained/image0_verilator.json"
CONFIGS = {  # name: (CLUSTER_ROWS, CLUSTER_COLUMNS, NUM_GLB_PSUM = PEs_X, NUM_GLB_WGHT = PEs_Y)
    "CR2 CC2 X4 Y3 (gốc)": ("2", "2", "4", "3"),
    "CR2 CC2 X4 Y4": ("2", "2", "4", "4"),
    "CR2 CC2 X2 Y3": ("2", "2", "2", "3"),
    "CR1 CC1 X4 Y3": ("1", "1", "4", "3"),
    "CR8 CC2 X2 Y3": ("8", "2", "2", "3"),
    "CR4 CC4 X4 Y3": ("4", "4", "4", "3"),
}
BASE_CFG = "CR2 CC2 X4 Y3 (gốc)"


def words(col):
    return math.ceil(len(column_entries(list(col))) / 2)


def cost(col):
    return sum(1 for v in col if v != 0) + (1 if col[-1] == 0 else 0)


# ---------------------------------------------------------------- 1. encoder: N:M patterns along the filters (M0 = 16)
def nm_column(M0, N, M, keep_last, rng):
    col = [0] * M0
    for g in range(M0 // M):
        pos = list(range(g * M, (g + 1) * M))
        keep = ([M0 - 1] + rng.sample(pos[:-1], N - 1)) if (keep_last and g == M0 // M - 1) else rng.sample(pos, N)
        for p in keep:
            col[p] = rng.choice([v for v in range(-127, 128) if v != 0])
    return col


def encoder_patterns():
    rng = random.Random(1)
    out = []
    for label, N, M, kl in [("2:4", 2, 4, False), ("2:4, giữ vị trí cuối", 2, 4, True), ("1:4", 1, 4, False),
                            ("2:8", 2, 8, False), ("4:16 theo cột, giữ vị trí cuối", 4, 16, True),
                            ("8:16 theo cột, giữ vị trí cuối", 8, 16, True)]:
        ws = [words(nm_column(16, N, M, kl, rng)) for _ in range(20000)]
        out.append({"pattern": label, "density": N / M, "ideal": 16 * N / M / 2,
                    "min": min(ws), "max": max(ws), "mean": sum(ws) / len(ws)})
    return out


# ---------------------------------------------------------------- 2. the rule, exhaustively
def rule_check():
    out = []
    for M0 in (16, 8, 4):
        for W in range(1, M0 // 2 + 1):
            ok_max, broken_min, n = 0, None, 0
            for k in range(0, 2 * W + 2):
                for pos in itertools.combinations(range(M0), k):
                    col = [0] * M0
                    for p in pos:
                        col[p] = 3
                    w = words(col)
                    n += 1
                    if cost(col) <= 2 * W:
                        ok_max = max(ok_max, w)
                    else:
                        broken_min = w if broken_min is None else min(broken_min, w)
            out.append({"M0": M0, "W": W, "columns": n, "max_words_rule": ok_max, "min_words_broken": broken_min})
    return out


def subadditivity(samples=200000):
    rng = random.Random(3)
    worst = 0
    for _ in range(samples):
        halves = []
        for _h in range(2):
            while True:
                h = [rng.choice([0, 0, 0, 5]) for _ in range(8)]
                if cost(h) <= 4:
                    break
            halves.append(h)
        worst = max(worst, words(halves[0] + halves[1]))
    return {"samples": samples, "max_words": worst, "budget": 4}


def examples():
    """Columns drawn in the report (M0 = 16, budget 4 words), each with the encoder's entries."""
    cols = {
        "a": [5, 0, 0, 7, 0, 3, 2, 0, 0, 0, 6, 1, 4, 0, 9, 0],   # 2:4, last group without the last position
        "b": [5, 0, 0, 7, 0, 3, 2, 0, 0, 0, 6, 1, 4, 0, 0, 9],   # 2:4, last position kept
        "c": [5, 0, 0, 7, 0, 3, 2, 0, 0, 0, 6, 1, 4, 0, 0, 0],   # 7 values, last position 0
        "d": [5, 0, 8, 7, 0, 3, 2, 0, 0, 0, 6, 1, 4, 0, 0, 9],   # 9 values: breaks the rule
    }
    return {k: {"column": v, "entries": column_entries(v), "words": words(v), "cost": cost(v)} for k, v in cols.items()}


# ---------------------------------------------------------------- 3. hardware geometry per platform
def geometry(cfg):
    cap.PLATFORM.update(dict(zip(("CLUSTER_ROWS", "CLUSTER_COLUMNS", "NUM_GLB_PSUM", "NUM_GLB_WGHT"), cfg)))
    layers = cap.model_layers("vgg16_cifar_narrow")
    params = cap.params_for((1, 1), 64)
    with contextlib.redirect_stdout(io.StringIO()):
        ps = cap.build(layers, params)
        padded_layers, padded = cap.channel_pad.pad_first_layer(layers, ps)
        if padded:
            ps = cap.build(padded_layers, params)
    return [{"K": p.different_kernels_per_calculation, "M0": p.used_psum_per_PE, "sets": p.needed_wght_transmissions,
             "passes": p.needed_wght_cycles, "filters": p.filters, "used_iact_per_PE": p.used_iact_per_PE,
             "full_passes": cap.run_check(cap.lp.check_full_passes, p) is None}
            for p in ps if "Conv" in str(p.layer_name)]


# ---------------------------------------------------------------- 4. masks on the real checkpoints
def conv_weights(path):
    sd = torch.load(path, map_location="cpu", weights_only=False)
    sd = sd.get("model_state_dict", sd)
    return [v.numpy() for v in sd.values() if hasattr(v, "dim") and v.dim() == 4]


def columns(w, K, M0):
    """[F, C, kh, kw] -> [groups, C, kh, kw, M0]: filter f = pass * M0 * K + j * K + o sits at position j of the
    column of group (pass, o) (wght_stream_mapper.write_dense_wght_data_storage)."""
    passes = w.shape[0] // (M0 * K)
    a = w.reshape(passes, M0, K, *w.shape[1:])
    return np.moveaxis(a, 1, -1).reshape(-1, *w.shape[1:], M0)


def violations(w, K, M0, budget):
    nz = columns(w, K, M0) != 0
    return float(((nz.sum(-1) + ~nz[..., -1]) > budget).mean())


def rule_mask(w, K, M0, budget, sub=None):
    """Magnitude-optimal mask: in every block of `sub` positions (default the whole column) keep the last position and
    the largest budget - 1 of the others (keeping the last never loses: the slot is the end marker otherwise)."""
    sub = sub or M0
    col = np.abs(columns(w, K, M0)).reshape(-1, sub)
    keep = np.zeros_like(col, dtype=bool)
    if budget >= 1:
        keep[:, -1] = True
    if budget >= 2:
        order = np.argsort(-col[:, :-1], axis=-1)[:, :budget - 1]
        np.put_along_axis(keep[:, :-1], order, True, axis=-1)
    passes = w.shape[0] // (M0 * K)
    k = keep.reshape(passes, K, *w.shape[1:], M0)
    return np.moveaxis(k, -1, 1).reshape(w.shape)


def kept_l1(w, mask):
    return float(np.abs(w)[mask].sum() / np.abs(w).sum())


def slots(F, K, M0):
    out = {}
    for f in range(F):
        p, r = divmod(f, M0 * K)
        j, o = divmod(r, K)
        out[f] = ((p, o), j)
    return out


def relabel(m, KA, KB, M0):
    """Filter order for build B that puts build A's column i, position j at B's column i, position j."""
    F = m.shape[0]
    sa, sb = slots(F, KA, M0), slots(F, KB, M0)
    ga, gb = sorted({s[0] for s in sa.values()}), sorted({s[0] for s in sb.values()})
    inv_a = {(ga.index(s[0]), s[1]): f for f, s in sa.items()}
    return [inv_a[(gb.index(sb[f][0]), sb[f][1])] for f in range(F)]


def pe_block(m, K, M0):
    """Longest encoded PE block of a layer (option C): a PE holds 12 columns, 4 channels x 3 kx at one kernel row
    (channels taken as 4 consecutive ones per PE: an approximation of the mapper's channel split)."""
    col = columns(m, K, M0)
    G, C, KH, KW, _ = col.shape
    worst = 0
    for g in range(G):
        for ky in range(KH):
            for b in range(0, C, 4):
                s = sum(words([int(v != 0) for v in col[g, c, ky, kx]])
                        for c in range(b, min(b + 4, C)) for kx in range(KW))
                worst = max(worst, s)
    return worst


def main():
    res = {"encoder_patterns": encoder_patterns(), "rule": rule_check(), "subadditivity": subadditivity(),
           "examples": examples()}
    geo = {name: geometry(cfg) for name, cfg in CONFIGS.items()}
    res["geometry"] = geo
    g0 = geo[BASE_CFG]

    base = conv_weights(BASE_CKPT)
    # violations of the existing (unstructured) checkpoints, base platform grouping, conv 1-12
    viol = []
    for name in ("w50_ft", "w70_ft", "w80_ft", "w90_ft"):
        path = os.path.join(VARIANTS, name + ".pth")
        if not os.path.exists(path):
            continue
        ws = conv_weights(path)
        viol.append({"checkpoint": name, "zeros": float(np.mean([(w == 0).mean() for w in ws[1:]])),
                     "rule50": float(np.mean([violations(w, g["K"], g["M0"], g["M0"] // 2)
                                              for w, g in list(zip(ws, g0))[1:]])),
                     "rule25": float(np.mean([violations(w, g["K"], g["M0"], g["M0"] // 4)
                                              for w, g in list(zip(ws, g0))[1:]]))})
    res["violations"] = viol

    # longest PE block (option C) of the unstructured checkpoints and of the base model, base platform, conv 1-12
    ublocks = []
    for name in ("base", "w50_ft", "w70_ft", "w80_ft", "w90_ft"):
        path = BASE_CKPT if name == "base" else os.path.join(VARIANTS, name + ".pth")
        if not os.path.exists(path):
            continue
        ws = conv_weights(path)
        pairs = list(zip(ws, g0))[1:]
        ublocks.append({"checkpoint": name, "zeros": float(np.mean([(w == 0).mean() for w, _g in pairs])),
                        "block_words": sum(pe_block(w, g["K"], g["M0"]) for w, g in pairs),
                        "dense_words": sum(12 * math.ceil(g["M0"] / 2) for _w, g in pairs)})
    res["unstructured_blocks"] = ublocks

    # L1 share kept from the dense base model: unstructured vs column rule vs nested rules
    l1 = []
    for density in (2, 4):
        row = {"density": 1 / density}
        row["unstructured"] = float(np.mean([np.sort(np.abs(w).ravel())[::-1][:w.size // density].sum() /
                                             np.abs(w).sum() for w in base[1:]]))
        for sub in (16, 8, 4):
            row[f"block{sub}"] = float(np.mean([kept_l1(w, rule_mask(w, g["K"], g["M0"], sub // density, sub))
                                                for w, g in list(zip(base, g0))[1:]]))
        l1.append(row)
    res["l1_kept"] = l1

    # portability of a mask made for the base platform (rule 50 %), conv 1-12
    masks = [w * rule_mask(w, g["K"], g["M0"], g["M0"] // 2) for w, g in zip(base, g0)]
    port = []
    for name, g in geo.items():
        same = [(m, ga, gb) for m, ga, gb in list(zip(masks, g0, g))[1:] if ga["M0"] == gb["M0"]]
        plain = [violations(m, gb["K"], gb["M0"], gb["M0"] // 2) for m, ga, gb in list(zip(masks, g0, g))[1:]]
        relab = [violations(m[relabel(m, ga["K"], gb["K"], gb["M0"])], gb["K"], gb["M0"], gb["M0"] // 2)
                 for m, ga, gb in same]
        blocks = [(pe_block(m, gb["K"], gb["M0"]), 12 * math.ceil(gb["M0"] / 2), 12 * (gb["M0"] // 4))
                  for m, ga, gb in list(zip(masks, g0, g))[1:]]
        port.append({"config": name, "K": [x["K"] for x in g], "M0": [x["M0"] for x in g],
                     "violating_plain": float(np.mean(plain)), "layers_violating": sum(1 for v in plain if v > 0),
                     "violating_relabelled": float(np.mean(relab)) if relab else None,
                     "layers_same_M0": len(same),
                     "block_words": sum(b[0] for b in blocks), "dense_words": sum(b[1] for b in blocks),
                     "matched_words": sum(b[2] for b in blocks)})
    res["portability"] = port

    # weight sets per PE and layer (residency of the weights in the PE) and compute cycles per layer
    prof = json.load(open(PROFILE))
    conv_cycles = [l["phases"]["compute"]["cycles"] for l in prof["layers"] if l["info"]["name"].startswith("Conv")]
    res["capacity"] = [{"conv": i, "sets": g["sets"], "words_dense": g["sets"] * 96, "words_50": g["sets"] * 48,
                        "words_25": g["sets"] * 24, "compute_cycles": c}
                       for i, (g, c) in enumerate(zip(g0, conv_cycles))]
    res["profile_total"] = prof["total_cycles"]
    res["profile_phases"] = {k: sum(l["phases"].get(k, {}).get("cycles", 0) for l in prof["layers"])
                             for k in ("compute", "load_wght", "convert_iact", "writeback", "pooling")}

    with open(os.path.join(HERE, "analysis.json"), "w") as f:
        json.dump(res, f, indent=1, ensure_ascii=False)
    print(json.dumps({k: res[k] for k in ("encoder_patterns", "subadditivity", "violations", "l1_kept",
                                          "unstructured_blocks")},
                     indent=1, ensure_ascii=False))
    for p in port:
        print(p["config"], p["K"], "plain", round(p["violating_plain"], 3), "relab", p["violating_relabelled"],
              "block", p["block_words"], "/", p["dense_words"])


if __name__ == "__main__":
    main()
