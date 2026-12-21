# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""P0.5 step 2 (plan doc/experiments/2026-12-17_nm0_proposal/plan.md): the N:M0 column rule on the int8 weights the
toolchain sends to the hardware, not on the float checkpoint. For every checkpoint given (default: every
doc/demo_notebooks/vgg16_narrow_nm0/*.pth but the .last.pth files):

- builds it as doc/experiments/2026-12-08_vgg16_narrow/eval_int8.py and the testbench do (tools/nm0_geometry.
  build_checkpoint: trained_models.load_trained, onnx2model calibrated on 200 training images, test_onnx_model_flow.
  build_layers on its PLATFORM) and checks that the build's column geometry (K, M0, filters, channels of every conv) is
  the geometry_base.json the masks were made with;
- DRAM.DRAMContents + write_initial_data_to_dram, dram.weights[layer] (int8, [c][f][kernel column][kernel row], the
  padding channel of conv 0 dropped) turned to [f][c][row][column];
- per conv: columns over the budget of the checkpoint's density (models/nm0_mask.violations, the geometry of the
  build), and the words of every column in the real CSC encoder (open_eye.conv_wght_encoding.column_entries, two
  entries per word): the largest must be at most W = budget / 2 at the convs of the rule;
- quantization can only remove weights: the int8 non-zeros are a subset of the folded float non-zeros of the
  checkpoint (its model_state_dict); counts the weights rounded to 0 and the columns whose last position was rounded
  to 0 (the rule's cost is unchanged: one non-zero less, one end-of-column entry more);
- sensitivity: the same int8 weights with the filters shifted by one (f -> f + 1 mod F, what a toolchain that broke
  the filter order would send) and checked again; this must find violations, or the check could not catch a wrong order.

Exit status 1 if a checkpoint of the column rule (all but --nm0-group channel) has a column over the budget or over W
words at its convs. From the repository root (about 30 s per checkpoint, needs TensorFlow / onnx / CIFAR-10):
  venv/bin/python doc/experiments/2026-12-19_nm0_p0/check_int8_rule.py [checkpoint ...] [--json FILE]
Default --json: <this dir>/int8_rule.json when no checkpoint is given.
"""
import argparse
import glob
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, os.pardir, os.pardir, os.pardir))
sys.path[:0] = [os.path.join(REPO, "tools"), os.path.join(REPO, "models"), os.path.join(REPO, "test")]
import nm0_geometry as geo  # noqa: E402
import nm0_mask as nm  # noqa: E402

ORDER = ["nm50_os", "nm25_os", "nm50_ft", "nm25_ft", "nm25_g", "nm25_sr", "nm50_sub4_ft", "c24_ft", "nm25_ft12"]


def words(column):
    from open_eye.conv_wght_encoding import column_entries
    return math.ceil(len(column_entries([int(v) for v in column])) / 2)


def int8_convs(model, lps, params):
    """[(geometry entry, int8 weights [f][c][row][column] as in the DRAM)] of every conv of the build."""
    from open_eye import DRAM
    dram = DRAM.DRAMContents(model, lps)
    dram.write_initial_data_to_dram(model, lps, 0, 0)
    out = []
    for g in geo.conv_geometry(model, lps, params):
        d = np.asarray(dram.weights[g["layer"]])                              # [c][f][column][row]
        if d[g["channels"]:].any():
            raise AssertionError(f"conv {g['conv']}: padding channel not zero")
        out.append((g, d[:g["channels"]].transpose(1, 0, 3, 2).astype(np.int64)))
    return out


def check(path, base_geometry):
    net, ckpt, model, lps, params = geo.build_checkpoint(path)
    record = ckpt.get("nm0") or {}
    density = record.get("density")
    layers = record.get("layers", [])
    control = record.get("group") == "channel"
    floats = [m.weight.detach().numpy() for m in net.features if m.__class__.__name__ == "Conv2d"]
    convs, worst, worst_words = [], 0.0, 0
    for (g, q), w, b in zip(int8_convs(model, lps, params), floats, base_geometry["convs"]):
        i, K, M0 = g["conv"], g["K"], g["M0"]
        if (g["K"], g["M0"], g["filters"], g["channels"]) != (b["K"], b["M0"], b["filters"], b["channels"]):
            raise AssertionError(f"{path}: conv {i} built with K {K}, M0 {M0}, not the geometry of geometry_base.json")
        if np.any((q != 0) & (w == 0)):
            raise AssertionError(f"{path}: conv {i}: an int8 weight is non-zero where the float weight is 0")
        row = {"conv": i, "K": K, "M0": M0, "zero_int8": float((q == 0).mean()), "zero_float": float((w == 0).mean()),
               "rounded_to_zero": int(((q == 0) & (w != 0)).sum())}
        if density is not None:
            budget = nm.budget(density, M0)
            cols = nm.columns(q, K, M0)
            row["budget"] = budget
            row["violations"] = nm.violations(q, K, M0, budget)
            row["max_words"] = max(words(c) for c in cols.reshape(-1, M0))
            row["last_rounded_to_zero"] = int(((cols[..., -1] == 0) & (nm.columns(w, K, M0)[..., -1] != 0)).sum())
            row["violations_filters_shifted"] = nm.violations(np.roll(q, 1, axis=0), K, M0, budget)
            if control and i in layers:                   # conv 0 (3 channels) has no channel groups
                row["channel_violations"] = nm.channel_violations(q, record["block_budget"], record["sub"])
            if i in layers:
                worst = max(worst, row["violations"])
                worst_words = max(worst_words, row["max_words"])
        convs.append(row)
    selected = [r for r in convs if r["conv"] in layers]
    return {"file": os.path.relpath(path, REPO), "density": density, "layers": layers, "control": control,
            "max_violations": worst, "max_words": worst_words,
            "W": nm.budget(density, 16) // 2 if density else None,
            "min_violations_filters_shifted": min((r["violations_filters_shifted"] for r in selected), default=None),
            "rounded_to_zero": sum(r["rounded_to_zero"] for r in selected),
            "last_rounded_to_zero": sum(r.get("last_rounded_to_zero", 0) for r in selected),
            "zero_int8_selected": (sum(r["zero_int8"] * f.size for r, f in zip(convs, floats) if r["conv"] in layers)
                                   / max(1, sum(f.size for r, f in zip(convs, floats) if r["conv"] in layers))),
            "convs": convs}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("checkpoints", nargs="*")
    parser.add_argument("--json")
    args = parser.parse_args()
    with open(os.path.join(HERE, "geometry_base.json")) as f:
        base_geometry = json.load(f)
    paths = [os.path.abspath(p) for p in args.checkpoints] or [
        p for n in ORDER for p in glob.glob(os.path.join(REPO, "doc", "demo_notebooks", "vgg16_narrow_nm0", n + ".pth"))]
    out = args.json or (None if args.checkpoints else os.path.join(HERE, "int8_rule.json"))
    results, failed = {}, []
    for path in paths:
        name = os.path.splitext(os.path.basename(path))[0]
        r = results[name] = check(path, base_geometry)
        if r["density"] is None:
            print(f"{name}: no nm0 entry (not an N:M0 checkpoint); weights 0 int8 per conv: "
                  + " ".join(f"{100 * c['zero_int8']:.1f}" for c in r["convs"]))
            continue
        kind = "control (channel groups), " if r["control"] else ""
        print(f"{name:13s} {kind}density {r['density']}: columns over the budget after quantization "
              f"{100 * r['max_violations']:.2f} % (max over conv {r['layers'][0]}-{r['layers'][-1]}), largest column "
              f"{r['max_words']} words (W = {r['W']}), weights 0 int8 {100 * r['zero_int8_selected']:.2f} %, "
              f"rounded to 0: {r['rounded_to_zero']} ({r['last_rounded_to_zero']} last positions); filters shifted "
              f"by one: >= {100 * r['min_violations_filters_shifted']:.1f} % over", flush=True)
        if not r["control"] and (r["max_violations"] > 0 or r["max_words"] > r["W"]):
            failed.append(name)
    if out:
        with open(out, "w") as f:
            json.dump(results, f, indent=1)
    if failed:
        print("FAIL: " + ", ".join(failed))
        sys.exit(1)
    print("all column-rule checkpoints: 0 columns over the budget, every column within W words")


if __name__ == "__main__":
    main()
