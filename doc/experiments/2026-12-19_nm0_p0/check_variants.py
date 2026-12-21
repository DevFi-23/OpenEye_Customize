# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""P0.4 check, independent of the check train_cifar.py makes before saving: reads every checkpoint of
doc/demo_notebooks/vgg16_narrow_nm0/ (or the files given) and reports, from its folded weights (model_state_dict, what
onnx2model quantizes), the columns over the budget of every conv (models/nm0_mask.violations with the geometry of
geometry_base.json; for the channel control also nm0_mask.channel_violations), the weights 0 in conv 1-12 and in the
whole model, the float test accuracy and epochs train_cifar.py recorded, and the "nm0" entry. Writes variants.json
next to this script. From the repository root:
  venv/bin/python doc/experiments/2026-12-19_nm0_p0/check_variants.py [checkpoint ...]
"""
import glob
import json
import os
import sys

import torch

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, os.pardir, os.pardir, os.pardir))
sys.path.insert(0, os.path.join(REPO, "models"))
import nm0_mask as nm  # noqa: E402

ORDER = ["nm50_os", "nm25_os", "nm50_ft", "nm25_ft", "nm25_g", "nm25_sr", "nm50_sub4_ft", "c24_ft", "nm25_ft12"]


def check(path, geometry):
    ck = torch.load(path, map_location="cpu")
    sd = ck["model_state_dict"]
    convs = [sd[k] for k in sorted((k for k in sd if k.startswith("features.") and k.endswith(".weight")
                                    and sd[k].dim() == 4), key=lambda k: int(k.split(".")[1]))]
    weights = [v for k, v in sd.items() if k.endswith(".weight")]
    record = ck.get("nm0") or {}
    layers = record.get("layers", list(range(1, 13)))
    rows = []
    for i, (w, g) in enumerate(zip(convs, geometry["convs"])):
        row = {"conv": i, "zero": float((w == 0).float().mean()),
               "violations50": nm.violations(w, g["K"], g["M0"], nm.budget(0.5, g["M0"])),
               "violations25": nm.violations(w, g["K"], g["M0"], nm.budget(0.25, g["M0"]))}
        if record.get("group") == "channel" and i in layers:
            row["channel_violations"] = nm.channel_violations(w, record["block_budget"], record["sub"])
        rows.append(row)
    budget_key = "violations50" if record.get("density") == 0.5 else "violations25"
    selected = [rows[i] for i in layers]
    sizes = [convs[i].numel() for i in layers]
    return {"file": os.path.relpath(path, REPO), "init": ck.get("init"), "epoch": ck.get("epoch"),
            "float_accuracy": ck.get("test_accuracy"), "history": ck.get("history"),
            "nm0": {k: v for k, v in record.items() if k != "geometry"},
            "geometry_matches": record.get("geometry") == geometry,
            "zero_conv_selected": sum(r["zero"] * n for r, n in zip(selected, sizes)) / sum(sizes),
            "zero_model": sum(int((w == 0).sum()) for w in weights) / sum(w.numel() for w in weights),
            "max_violations_selected": max(r[budget_key] for r in selected),
            "max_channel_violations": max((r.get("channel_violations", 0.0) for r in selected), default=0.0),
            "convs": rows}


def main():
    with open(os.path.join(HERE, "geometry_base.json")) as f:
        geometry = json.load(f)
    paths = sys.argv[1:] or [p for n in ORDER for p in
                             glob.glob(os.path.join(REPO, "doc", "demo_notebooks", "vgg16_narrow_nm0", n + ".pth"))]
    results = {}
    for path in paths:
        name = os.path.splitext(os.path.basename(path))[0]
        r = results[name] = check(path, geometry)
        extra = (f", channel groups over: {100 * r['max_channel_violations']:.2f} %"
                 if r["nm0"].get("group") == "channel" else "")
        print(f"{name:13s} float {r['float_accuracy']:.2f} %, epoch {r['epoch']}, weights 0: conv "
              f"{r['nm0'].get('layers', [1])[0]}-{r['nm0'].get('layers', [12])[-1]} "
              f"{100 * r['zero_conv_selected']:.2f} %, model {100 * r['zero_model']:.2f} %, columns over the "
              f"budget (max over these convs): {100 * r['max_violations_selected']:.2f} %{extra}, geometry "
              f"{'=' if r['geometry_matches'] else '!='} geometry_base.json")
    if not sys.argv[1:]:
        with open(os.path.join(HERE, "variants.json"), "w") as f:
            json.dump(results, f, indent=1)


if __name__ == "__main__":
    main()
