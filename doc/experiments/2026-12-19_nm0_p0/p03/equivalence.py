# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""P0.3 check: without --nm0, the new models/train_cifar.py writes the same checkpoint and .last.pth, bit for bit, as
the one before P0.3, for training from scratch, --prune (fine-tune and one-shot) and --act-sparsity, on random images in
place of CIFAR-10 (300 train / 40 test: 3 steps per epoch). Usage, from the repository root:
  git show bf71c39:models/train_cifar.py > /tmp/train_cifar_old.py
  venv/bin/python doc/experiments/2026-12-19_nm0_p0/p03/equivalence.py /tmp/train_cifar_old.py <work directory>
Prints one line per case: checkpoint identical / .last.pth identical (2026-12-19: all True).
"""
import importlib.util
import os
import sys

import numpy as np
import torch

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 4))
sys.path[:0] = [os.path.join(REPO, "models"), os.path.join(REPO, "test")]
from open_eye import data_create  # noqa: E402
from cifar_vgg import fold_batchnorm  # noqa: E402
from test_train_nm0 import trained_like  # noqa: E402


def images(split, indices):
    n = 300 if split == "train" else 40
    rng = np.random.default_rng(0 if split == "train" else 1)
    return rng.standard_normal((n, 3, 32, 32)).astype(np.float32), rng.integers(0, 10, n)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def same(a, b):
    if isinstance(a, torch.Tensor):
        return isinstance(b, torch.Tensor) and torch.equal(a, b)
    if isinstance(a, dict):
        return isinstance(b, dict) and a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def main():
    old_path, work = sys.argv[1], sys.argv[2]
    os.makedirs(work, exist_ok=True)
    data_create.cifar10_images = images
    old = load("train_cifar_old", old_path)
    new = load("train_cifar_new", os.path.join(REPO, "models", "train_cifar.py"))
    init = os.path.join(work, "init.pth")
    m = trained_like(4)
    torch.save({"arch": "vgg16_narrow", "dataset": "cifar10", "bn_state_dict": m.state_dict(),
                "model_state_dict": fold_batchnorm(m).state_dict()}, init)
    cases = {"scratch": ["--epochs", "2"],
             "prune": ["--init", init, "--prune", "0.7", "--epochs", "2", "--lr", "0.01"],
             "act": ["--init", init, "--act-sparsity", "0.6", "--epochs", "1", "--lr", "0.01"],
             "prune_os": ["--init", init, "--prune", "0.5", "--epochs", "0"]}
    for name, args in cases.items():
        results = []
        for module, tag in ((old, "old"), (new, "new")):
            out = os.path.join(work, f"{name}_{tag}.pth")
            sys.argv = ["train_cifar.py", *args, "--out", out]
            module.main()                                   # the new main reads sys.argv when argv is None
            last = os.path.splitext(out)[0] + ".last.pth"
            trained = args[args.index("--epochs") + 1] != "0"
            results.append((torch.load(out, map_location="cpu"),
                            torch.load(last, map_location="cpu") if trained else None))
        (a, la), (b, lb) = results
        print(name, "checkpoint identical:", same(a, b), "| .last.pth identical:",
              same(la, lb) if la is not None else "n/a (no training)")


if __name__ == "__main__":
    main()
