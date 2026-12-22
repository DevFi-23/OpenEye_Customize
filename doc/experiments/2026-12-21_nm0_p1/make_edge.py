# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""N:M0 P1.5 (plan doc/experiments/2026-12-17_nm0_proposal/plan.md): the edge checkpoints of the RTL gate, edge50 and
edge25, made from the base VGG16-narrow (doc/demo_notebooks/cifar10_vgg16_narrow_model.pth).

In every weight column of conv 1-12 (geometry of geometry_base.json, models/nm0_mask.columns; conv 0 and the Dense
layer stay dense, decision D3 of the plan):
- the last position j = M0 - 1 is 0 and the budget - 1 largest |folded weight| of the other positions are kept, so the
  column costs exactly the budget (budget - 1 entries + the end-of-column entry the zero last position needs): the
  longest column the rule allows, reached through the end entry (8 entries = 4 words at 50 %, 4 = 2 words at 25 %);
- round(10 %) of the columns, picked at random (seed 0), are all zero: 1 word, so PEs with such a column have a
  shorter block and FILLER words after it.
Kept weights smaller than one int8 step of their layer (max |w| of the masked layer / 127, the per-tensor symmetric
scale of onnx2model.quantize_to_int8_static) are raised to one step, sign kept, so the quantization removes none.

Applied to model_state_dict (the folded weights trained_models.load_trained reads) and to bn_state_dict (conv weight =
folded weight / factor, factor = gamma / sqrt(var + eps) as cifar_vgg.fold_batchnorm), saved in the format of
models/train_cifar.py with an "nm0" entry (method "edge") and the float accuracy of the folded network (it does not
matter: the gate only checks that the chip computes what the toolchain computes).

Check (after making, or alone with --check-only): each checkpoint built as the testbench builds it
(tools/nm0_geometry.build_checkpoint), its int8 weights from the DRAM: in conv 1-12 every column is either all zero or
has budget - 1 non-zeros and a zero last position; conv 0 is the base's; longest_wght_block = W x used_iact_per_PE
and equal to an independent count of get_wght_stream's own blocks (p12_longest.run); at least one PE block is shorter.
From the repository root (about 2 minutes, needs TensorFlow / onnx / CIFAR-10):
  venv/bin/python doc/experiments/2026-12-21_nm0_p1/make_edge.py [--check-only] [--json FILE]
Checkpoints: doc/demo_notebooks/vgg16_narrow_nm0/edge50.pth, edge25.pth (ignored by git).
"""
import argparse
import json
import os
import sys

import numpy as np
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, os.pardir, os.pardir, os.pardir))
sys.path[:0] = [HERE, os.path.join(REPO, "doc", "experiments", "2026-12-19_nm0_p0"), os.path.join(REPO, "tools"),
                 os.path.join(REPO, "models"), os.path.join(REPO, "src")]
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "-1")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
import nm0_mask as nm  # noqa: E402

BASE = os.path.join(REPO, "doc", "demo_notebooks", "cifar10_vgg16_narrow_model.pth")
OUT = os.path.join(REPO, "doc", "demo_notebooks", "vgg16_narrow_nm0")
GEOMETRY = os.path.join(REPO, "doc", "experiments", "2026-12-19_nm0_p0", "geometry_base.json")
EDGES = {"edge50": 0.5, "edge25": 0.25}
LAYERS = list(range(1, 13))
ZERO_COLUMNS = 0.10
SEED = 0
BN_EPS = 1e-5                                        # torch.nn.BatchNorm2d default, what cifar_vgg uses


def conv_keys(state):
    """Weight keys of the convs of a state dict, in conv order (4-D tensors; the classifier's weight is 2-D)."""
    return [k for k, v in state.items() if k.endswith(".weight") and v.dim() == 4]


def edge_mask(score, K, M0, budget, rng):
    """Mask (True = kept) [F, C, kh, kw]: last position dropped, budget - 1 largest others kept, round(ZERO_COLUMNS n)
    random columns all dropped. Also returns the number of all-zero columns."""
    cols = nm.columns(score, K, M0)
    flat = cols.reshape(-1, M0)
    keep = np.zeros(flat.shape, dtype=bool)
    order = np.argsort(-flat[:, :-1], axis=-1, kind="stable")[:, :budget - 1]
    np.put_along_axis(keep[:, :-1], order, True, axis=-1)
    zero = rng.choice(len(flat), int(round(ZERO_COLUMNS * len(flat))), replace=False)
    keep[zero] = False
    return nm.uncolumns(keep.reshape(cols.shape), K, M0), len(zero)


def make(name, density, geometry):
    ckpt = torch.load(BASE, map_location="cpu", weights_only=False)
    folded, bn = ckpt["model_state_dict"], ckpt["bn_state_dict"]
    fkeys, bkeys = conv_keys(folded), conv_keys(bn)
    if len(fkeys) != len(bkeys) or len(fkeys) != len(geometry["convs"]):
        raise AssertionError(f"{len(fkeys)} folded convs, {len(bkeys)} unfolded, {len(geometry['convs'])} in geometry")
    rng = np.random.default_rng(SEED)
    budgets, layers = [], []
    for i in LAYERS:
        g = geometry["convs"][i]
        K, M0 = g["K"], g["M0"]
        budget = nm.budget(density, M0)
        fk, bk = fkeys[i], bkeys[i]
        bn_prefix = bk.rsplit(".", 2)[0] + "." + str(int(bk.split(".")[1]) + 1)      # features.<n+1> = its BatchNorm2d
        factor = bn[bn_prefix + ".weight"] / torch.sqrt(bn[bn_prefix + ".running_var"] + BN_EPS)
        w = folded[fk]
        if not torch.allclose(bn[bk] * factor[:, None, None, None], w, rtol=1e-5, atol=1e-7):
            raise AssertionError(f"conv {i}: {bk} * factor of {bn_prefix} is not {fk}: wrong key pairing")
        mask_np, zero_cols = edge_mask(w.abs().numpy(), K, M0, budget, rng)
        mask = torch.from_numpy(mask_np)
        w = w * mask
        step = w.abs().max() / 127
        small = mask & (w.abs() < step)
        w = torch.where(small, torch.sign(w) * step, w)
        folded[fk] = w
        bn[bk] = w / factor[:, None, None, None]
        budgets.append(budget)
        layers.append({"conv": i, "K": K, "M0": M0, "budget": budget, "columns": int(mask_np.size // M0),
                       "zero_columns": zero_cols, "kept": int(mask_np.sum()), "raised_to_one_step": int(small.sum())})
    from cifar_vgg import CifarVGG
    from open_eye import data_create
    net = CifarVGG(ckpt["arch"], batch_norm=False)
    net.load_state_dict(folded)
    net.eval()
    x, y = data_create.cifar10_images("test", range(10000))
    x, y = torch.from_numpy(np.asarray(x)), torch.as_tensor(np.asarray(y))
    with torch.no_grad():
        acc = 100.0 * sum(int((net(x[i:i + 1000]).argmax(1) == y[i:i + 1000]).sum()) for i in range(0, 10000, 1000)) / 10000
    weights = [v for k, v in folded.items() if k.endswith(".weight") and v.dim() >= 2]
    ckpt.update(model_state_dict=folded, bn_state_dict=bn, test_accuracy=acc, init=os.path.basename(BASE),
                epoch=0, history=[acc],
                weight_zero_fraction=sum(int((v == 0).sum()) for v in weights) / sum(v.numel() for v in weights),
                nm0={"density": density, "budget": budgets, "method": "edge", "layers": LAYERS, "srste_decay": None,
                     "final_epochs": 0, "geometry": geometry,
                     "edge": {"zero_columns": ZERO_COLUMNS, "seed": SEED, "last_position": "zero",
                              "kept_per_column": "budget - 1", "tool": os.path.relpath(__file__, REPO)}})
    path = os.path.join(OUT, name + ".pth")
    torch.save(ckpt, path)
    print(f"{name}: saved {os.path.relpath(path, REPO)}, float accuracy {acc:.2f} %, conv 1-12 zero columns "
          f"{sum(r['zero_columns'] for r in layers)} of {sum(r['columns'] for r in layers)}, raised to one step "
          f"{sum(r['raised_to_one_step'] for r in layers)}", flush=True)
    return {"file": os.path.relpath(path, REPO), "float_accuracy": acc, "layers": layers}


def check(name, density):
    """The int8 columns and the PE blocks of the built checkpoint (see the module docstring)."""
    import nm0_geometry as geo
    from check_int8_rule import int8_convs
    import p12_longest
    path = os.path.join(OUT, name + ".pth")
    _net, _ckpt, model, lps, params = geo.build_checkpoint(path)
    base_int8 = check.base_int8
    rows, bad = [], []
    for (g, q), qb in zip(int8_convs(model, lps, params), base_int8):
        i, K, M0 = g["conv"], g["K"], g["M0"]
        row = {"conv": i}
        if i in LAYERS:
            budget = nm.budget(density, M0)
            cols = nm.columns(q, K, M0).reshape(-1, M0)
            nnz = (cols != 0).sum(-1)
            zero = nnz == 0
            edge = (nnz == budget - 1) & (cols[:, -1] == 0)
            row.update(columns=len(cols), zero_columns=int(zero.sum()), edge_columns=int(edge.sum()),
                       other_columns=int((~zero & ~edge).sum()), cost_max=int(nm.column_cost(q, K, M0).max()))
            if row["other_columns"] or row["cost_max"] != budget:
                bad.append((name, row))
        else:
            row["same_as_base"] = bool(np.array_equal(q, qb))
            if i == 0 and not row["same_as_base"]:
                bad.append((name, row))
        rows.append(row)
    blocks = p12_longest.run(path)
    for row, b in zip(rows, blocks):
        row.update(longest=b["longest"], independent=b["independent"], shortest=b["shortest"], dense=b["dense"],
                   expected_rule=b["expected_rule"])
        if b["longest"] != b["independent"] or (row["conv"] in LAYERS and (
                b["longest"] != b["expected_rule"] or b["shortest"] >= b["longest"])):
            bad.append((name, row))
    print(f"{name}: conv 1-12 columns: edge {sum(r.get('edge_columns', 0) for r in rows)}, all zero "
          f"{sum(r.get('zero_columns', 0) for r in rows)}, other {sum(r.get('other_columns', 0) for r in rows)}; "
          f"longest per conv {[r['longest'] for r in rows]}, shortest {[r['shortest'] for r in rows]}", flush=True)
    return rows, bad


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check-only", action="store_true", help="check existing edge50 / edge25, make nothing")
    parser.add_argument("--json", default=os.path.join(HERE, "p15_edge.json"))
    args = parser.parse_args()
    with open(GEOMETRY) as f:
        geometry = json.load(f)
    result = {}
    if not args.check_only:
        for name, density in EDGES.items():
            result[name] = {"make": make(name, density, geometry)}
    import nm0_geometry as geo
    from check_int8_rule import int8_convs
    _n, _c, model, lps, params = geo.build_checkpoint(BASE)
    check.base_int8 = [q for _g, q in int8_convs(model, lps, params)]
    failed = []
    for name, density in EDGES.items():
        rows, bad = check(name, density)
        result.setdefault(name, {})["check"] = rows
        failed += bad
    with open(args.json, "w") as f:
        json.dump(result, f, indent=1)
    if failed:
        print("FAIL:", failed)
        sys.exit(1)
    print("edge50 / edge25: every int8 column of conv 1-12 is all zero or at the budget through its end entry; conv 0 "
          "= base; longest block = W x used_iact_per_PE = independent count, shorter PE blocks present")


if __name__ == "__main__":
    main()
