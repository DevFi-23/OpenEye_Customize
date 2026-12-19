# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""paired_compare.py: per-image comparison of the base VGG16-narrow with the 30 % / 50 % zero-weight variants on the
10,000 CIFAR-10 test images, chip int8 arithmetic (eval_int8.Hardware) and float: how many images only one of the two
gets right. Answer to "why are these above the base?" (2026-12-11): the float models are equal and the chip difference
(13-20 images) is not significant (McNemar). Output paired_compare.json. From the repository root:
  venv/bin/python doc/experiments/2026-12-10_sparsity_sweep/paired_compare.py"""
import os, sys, json, numpy as np
sys.argv = ["x"]
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "2026-12-08_vgg16_narrow"))
import eval_int8 as E
from open_eye import data_create, onnx2model as o2m
import torch
REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 3))
V = os.path.join(REPO, "doc", "demo_notebooks")
cks = {"base": f"{V}/cifar10_vgg16_narrow_model.pth", "w30": f"{V}/vgg16_narrow_sparsity/w30_ft.pth",
       "w50": f"{V}/vgg16_narrow_sparsity/w50_ft.pth"}
images, labels = data_create.dataset_images("cifar10", "test", range(10000))
pred, fpred = {}, {}
for k, ck in cks.items():
    net, ckpt, ds, model, lps, params, graph = E.build(ck)
    dram, _ = E.flow.reference(model, lps, params, images[0])
    hw = E.Hardware(model, lps, dram)
    p, f = [], []
    for b in range(0, 10000, 250):
        x = images[b:b + 250]
        out, _ = hw.run(o2m.quantize_input(model, x))
        p.append(out.argmax(1))
        with torch.no_grad():
            f.append(net(torch.from_numpy(x)).numpy().argmax(1))
    pred[k], fpred[k] = np.concatenate(p), np.concatenate(f)
    print(k, "chip", (pred[k] == labels).mean() * 100, "float", (fpred[k] == labels).mean() * 100, flush=True)
res = {}
for k in ("w30", "w50"):
    for name, P in (("chip", pred), ("float", fpred)):
        b_ok, k_ok = P["base"] == labels, P[k] == labels
        res[f"{k}_{name}"] = {"only_variant_right": int((~b_ok & k_ok).sum()), "only_base_right": int((b_ok & ~k_ok).sum()),
                              "different_prediction": int((P["base"] != P[k]).sum())}
acc = {k: {"chip": float((pred[k] == labels).mean() * 100), "float": float((fpred[k] == labels).mean() * 100)} for k in cks}
for r in res.values():
    n = r["only_variant_right"] + r["only_base_right"]
    r["mcnemar_z"] = (r["only_variant_right"] - r["only_base_right"]) / n ** 0.5 if n else 0.0
print(json.dumps({"accuracy": acc, "paired": res}, indent=1))
json.dump({"accuracy": acc, "paired": res}, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "paired_compare.json"), "w"), indent=1)
