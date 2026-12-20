"""train_cifar.py [--arch vgg16_narrow] [--epochs N] [--seed S] [--lr LR] [--out FILE] [--resume]
                [--init CKPT [--prune F | --nm0 D --nm0-geometry JSON [--nm0-layers A-B] [--nm0-method fixed|srste]
                 [--srste-decay L] [--nm0-final-epochs N] [--nm0-sub S] [--nm0-group column|channel]]
                 [--act-sparsity S]]

Trains a models/cifar_vgg.CifarVGG network (batch normalization after every convolution) on CIFAR-10
(open_eye.data_create.cifar10_images: per-channel mean / std normalisation) for the OpenEye toolchain: SGD with
Nesterov momentum 0.9, weight decay 5e-4, batch 128, one-cycle learning rate up to 0.1, random crops (4-pixel zero
padding) and horizontal flips, cross-entropy. Seeded, CPU (about 80 s per epoch for vgg16_narrow on 6 threads).

The saved checkpoint holds the network with the batch normalization folded into the convolutions (cifar_vgg.
fold_batchnorm), the graph onnx2model quantizes: model_state_dict (folded), arch, dataset "cifar10", epoch,
test_accuracy (of the folded network, float) and bn_state_dict (the trained network before folding). Default
doc/demo_notebooks/cifar10_<arch>_model.pth (ignored by git, like the MNIST checkpoints); <out stem>.last.pth holds the
state after every epoch for --resume (a run can stop and go on later). Run from the repository root with the project venv:
  venv/bin/python models/train_cifar.py --arch vgg16_narrow --epochs 40

Sparse variants of a trained network (doc/experiments/2026-12-10_sparsity_sweep.md), from --init (its bn_state_dict):
--prune F sets the fraction F of the weights of every Conv / Dense layer to 0 (smallest |w| per layer; they stay 0 while
training); --act-sparsity S puts a fixed per-channel threshold before every ReLU, ReLU(x - t_c), t_c = max(0, quantile S
of the channel's ReLU input on 500 training images, layer after layer), so that at least the fraction S of every
channel's outputs is 0; the batch normalization's scale and shift stay fixed while training (the network cannot move
the threshold away) and the threshold is folded into the conv bias (the hardware computes it as a bias). --epochs 0
saves the variant without training (one-shot); otherwise fine-tune, e.g. --epochs 3 --lr 0.01:
  venv/bin/python models/train_cifar.py --init doc/demo_notebooks/cifar10_vgg16_narrow_model.pth --prune 0.9 \
      --epochs 3 --lr 0.01 --out doc/demo_notebooks/vgg16_narrow_sparsity/w90_ft.pth

Column-bounded weights for OpenEye's CSC weight blocks (N:M0, plan doc/experiments/2026-12-17_nm0_proposal/plan.md,
step P0.3; models/nm0_mask.py), instead of --prune: --nm0 D (density 0.5 or 0.25) keeps, in every weight column of a
PE (one position (c, ky, kx), the M0 filters of a group, from the --nm0-geometry JSON of tools/nm0_geometry.py, checked
against the model), the last position and the 2W - 1 others of largest |weight after folding the batch normalization|
(2W = D * M0), so every column fits W words. Only the convs of --nm0-layers (default 1-12: conv 0 and the Dense layer
stay dense). --nm0-method fixed (default): the mask of the --init network is applied and applied again after every
step (as --prune). srste: the weights stay dense parameters, the forward uses w * M with the gradient passed straight
through to w, lambda (1 - M) w (--srste-decay, default 2e-4, Zhou et al., ICLR 2021) is added to the gradient before
every step and M is recomputed from the current weights after it; after --epochs epochs the mask is fixed and
--nm0-final-epochs (default 2) more epochs train with it (the one-cycle schedule spans all of them). --epochs 0 only
projects (no training, whatever the method). Before saving, every column of the folded weights of these convs is checked
against the rule (an error otherwise); the checkpoint gets "nm0": {density, budget (per layer), method, layers,
srste_decay, final_epochs, geometry}; its state dicts have the usual keys. Controls of plan step P0.4: --nm0-sub S
cuts every column into blocks of S positions, each keeping its last position and D * S - 1 others (S = 4 at 50 %: 2:4
along the filters, still within the column rule); --nm0-group channel keeps the D * S highest of every S (default 4)
consecutive input channels (NVIDIA's 2:4, not the hardware rule; the check before saving is then per channel group);
both add group, sub, block_budget to "nm0". E.g.:
  venv/bin/python models/train_cifar.py --init doc/demo_notebooks/cifar10_vgg16_narrow_model.pth --nm0 0.5 \
      --nm0-geometry doc/experiments/2026-12-19_nm0_p0/geometry_base.json --epochs 3 --lr 0.01 \
      --out doc/demo_notebooks/vgg16_narrow_nm0/nm50_ft.pth
"""
import argparse
import json
import os
import sys
import time

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, os.pardir))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "src"))
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "-1")
from cifar_vgg import CONFIGS, CifarVGG, fold_batchnorm  # noqa: E402
import nm0_mask as nm  # noqa: E402

BATCH = 128


def accuracy(model, x, y, batch=1000):
    model.eval()
    correct = 0
    with torch.no_grad():
        for i in range(0, len(x), batch):
            correct += int((model(x[i:i + batch]).argmax(1) == y[i:i + batch]).sum())
    return 100.0 * correct / len(x)


def augment(x, generator):
    """Random 32 x 32 crop of the image padded by 4 zero pixels (the mean colour after normalisation) and a random
    horizontal flip, per image."""
    n, _, h, w = x.shape
    padded = F.pad(x, (4, 4, 4, 4))
    dy = torch.randint(0, 9, (n,), generator=generator)
    dx = torch.randint(0, 9, (n,), generator=generator)
    flip = torch.rand(n, generator=generator) < 0.5
    out = torch.empty_like(x)
    for i in range(n):
        crop = padded[i, :, dy[i]:dy[i] + h, dx[i]:dx[i] + w]
        out[i] = crop.flip(2) if flip[i] else crop
    return out


def weighted_layers(model):
    """The Conv2d and Linear layers of a CifarVGG, in order."""
    return [m for m in list(model.features) + [model.classifier] if isinstance(m, (nn.Conv2d, nn.Linear))]


def prune_masks(model, fraction):
    """Unstructured magnitude pruning: per Conv / Dense layer, the round(fraction * size) weights of smallest |w| set to 0.
    Returns the masks (1 = kept), which training applies again after every step."""
    masks = []
    with torch.no_grad():
        for m in weighted_layers(model):
            w = m.weight
            k = int(round(fraction * w.numel()))
            mask = torch.ones_like(w)
            if k > 0:
                order = torch.argsort(w.abs().flatten())
                mask.view(-1)[order[:k]] = 0.0
            w.mul_(mask)
            masks.append(mask)
    return masks


def relus(model):
    return [m for m in model.features if isinstance(m, nn.ReLU)]


def install_shifts(model, shifts):
    """Subtract a fixed per-channel threshold before every ReLU (forward pre-hooks): ReLU(x - t). Folded into the conv
    bias afterwards (fold_with_shifts), so the hardware computes it as a bias, unchanged."""
    for relu, t in zip(relus(model), shifts):
        relu.register_forward_pre_hook(lambda module, inputs, t=t: (inputs[0] - t[None, :, None, None],))


def activation_shifts(model, images, target, batch=250):
    """Per-channel thresholds t_c = max(0, quantile_target of the ReLU input of channel c) on these images, layer after
    layer with the thresholds of the layers before applied, so that at least the fraction `target` of every channel's
    activations is 0 (channels already sparser keep t = 0)."""
    model.eval()
    shifts = []
    for layer, relu in enumerate(relus(model)):
        captured = []
        handle = relu.register_forward_pre_hook(lambda module, inputs: captured.append(inputs[0].detach()))
        install_shifts_tmp = [r.register_forward_pre_hook(lambda module, inputs, t=t: (inputs[0] - t[None, :, None, None],))
                              for r, t in zip(relus(model)[:layer], shifts)]
        with torch.no_grad():
            for i in range(0, len(images), batch):
                model(images[i:i + batch])
        handle.remove()
        for h in install_shifts_tmp:
            h.remove()
        x = torch.cat(captured).transpose(0, 1).reshape(captured[0].shape[1], -1)      # [channel][values]
        q = torch.stack([torch.quantile(row, target) for row in x])
        shifts.append(torch.clamp(q, min=0.0))
    return shifts


def fold_with_shifts(model, shifts):
    """fold_batchnorm, with the ReLU thresholds subtracted from the conv biases."""
    folded = fold_batchnorm(model)
    if shifts:
        convs = [m for m in folded.features if isinstance(m, nn.Conv2d)]
        with torch.no_grad():
            for conv, t in zip(convs, shifts):
                conv.bias.sub_(t)
    return folded


def zero_fraction(model):
    layers = weighted_layers(model)
    return sum(int((m.weight == 0).sum()) for m in layers) / sum(m.weight.numel() for m in layers)


# ---------------------------------------------------------------- N:M0 column-bounded weights (--nm0)
def parse_layers(text, count):
    """'1-12' or '0,3,5-7' -> sorted conv indices, each in [0, count)."""
    layers = set()
    try:
        for part in text.split(","):
            a, _, b = part.strip().partition("-")
            layers.update(range(int(a), int(b if b else a) + 1))
    except ValueError:
        raise ValueError(f"--nm0-layers {text!r}: use e.g. 1-12 or 0,3,5-7") from None
    if not layers or min(layers) < 0 or max(layers) >= count:
        raise ValueError(f"--nm0-layers {text!r}: conv indices 0 ... {count - 1}")
    return sorted(layers)


def read_nm0_geometry(path, model):
    """The JSON of tools/nm0_geometry.py, checked against the model's convs (count, filters, input channels)."""
    with open(path) as f:
        geometry = json.load(f)
    convs = [m for m in model.features if isinstance(m, nn.Conv2d)]
    entries = geometry.get("convs", [])
    if len(entries) != len(convs):
        raise ValueError(f"{path}: {len(entries)} convs, the model has {len(convs)}")
    for g, conv in zip(entries, convs):
        if (g["filters"], g["channels"]) != (conv.out_channels, conv.in_channels):
            raise ValueError(f"{path}: conv {g['conv']} has {g['filters']} filters / {g['channels']} channels, the "
                             f"model {conv.out_channels} / {conv.in_channels}")
    return geometry


class StraightThrough(torch.autograd.Function):
    """w * mask in the forward pass; the gradient goes to all of w unmasked (straight-through estimator)."""

    @staticmethod
    def forward(ctx, w, mask):
        return w * mask

    @staticmethod
    def backward(ctx, grad):
        return grad, None


class NM0:
    """Column-bounded masks (nm0_mask.project of folded_score) on the selected convs of a CifarVGG with batch
    normalization. mode "fixed": the weights are masked, again after every step. mode "ste" (SR-STE): the weights stay
    dense, the convs' forward uses StraightThrough(w, M) (an instance attribute: the state dict keeps its keys),
    before_step adds decay * (1 - M) * w to the gradient, after_step recomputes M. fix() ends SR-STE: final
    projection, weights masked, plain forward.
    sub: blocks of sub positions of a column, each keeping its last position and density * sub - 1 others (nested
    masks; the whole column still meets the rule for density * M0). group "channel" (control, not the hardware rule):
    the density * sub highest of every sub (default 4) consecutive input channels, nm0_mask.channel_project."""

    def __init__(self, model, geometry, layers, density, method="fixed", decay=2e-4, sub=None, group="column"):
        if method not in ("fixed", "srste"):
            raise ValueError(f"--nm0-method {method!r}: fixed or srste")
        if group not in ("column", "channel"):
            raise ValueError(f"--nm0-group {group!r}: column or channel")
        pairs = nm.conv_bn_pairs(model)
        self.layers, self.density, self.method, self.decay = list(layers), density, method, decay
        self.group, self.sub = group, (4 if sub is None and group == "channel" else sub)
        self.pairs = [pairs[i] for i in self.layers]
        self.geometry = [geometry["convs"][i] for i in self.layers]
        self.budgets = [nm.budget(density, g["M0"]) for g in self.geometry]          # per whole column
        block = self.sub if self.sub is not None else None
        if block is not None:
            keep = density * block
            if abs(keep - round(keep)) > 1e-9 or not 1 <= round(keep) <= block:
                raise ValueError(f"density {density} in blocks of {block}: density * {block} = {keep} is not an "
                                 f"integer in [1, {block}]")
            self.block_budget = int(round(keep))
        else:
            self.block_budget = None
        self.unit = "columns" if group == "column" else "channel groups"
        self.masks, self.mode = [], None
        self.project()
        if method == "fixed":
            self.fix(project=False)
        else:
            self.mode = "ste"
            for k, (conv, _) in enumerate(self.pairs):
                conv.forward = (lambda x, conv=conv, k=k:
                                conv._conv_forward(x, StraightThrough.apply(conv.weight, self.masks[k]), conv.bias))

    def project(self):
        if self.group == "channel":
            self.masks = [nm.channel_project(nm.folded_score(conv, bn), self.block_budget, self.sub)
                          for conv, bn in self.pairs]
            return
        self.masks = [nm.project(nm.folded_score(conv, bn), g["K"], g["M0"],
                                 b if self.sub is None else self.block_budget, self.sub)
                      for (conv, bn), g, b in zip(self.pairs, self.geometry, self.budgets)]

    def apply(self):
        with torch.no_grad():
            for (conv, _), mask in zip(self.pairs, self.masks):
                conv.weight.mul_(mask)

    def fix(self, project=True):
        """Fixed mask from now on (the final projection of SR-STE): weights masked, the convs' own forward."""
        if project:
            self.project()
        for conv, _ in self.pairs:
            conv.__dict__.pop("forward", None)
        self.mode = "fixed"
        self.apply()

    def before_step(self):
        if self.mode == "ste" and self.decay:
            with torch.no_grad():
                for (conv, _), mask in zip(self.pairs, self.masks):
                    if conv.weight.grad is not None:
                        conv.weight.grad.add_(self.decay * (~mask) * conv.weight)

    def after_step(self):
        if self.mode == "fixed":
            self.apply()
        else:
            self.project()

    def violations(self, folded):
        """Fraction of violating columns per selected conv of the folded network (all 0 after fix())."""
        convs = [m for m in folded.features if isinstance(m, nn.Conv2d)]
        if self.group == "channel":
            return [nm.channel_violations(convs[i].weight.detach(), self.block_budget, self.sub) for i in self.layers]
        return [nm.violations(convs[i].weight.detach(), g["K"], g["M0"], b)
                for i, g, b in zip(self.layers, self.geometry, self.budgets)]

    def state_dict(self):
        return {"mode": self.mode, "masks": [m.clone() for m in self.masks]}

    def load_state_dict(self, state):
        self.masks = [m.clone() for m in state["masks"]]
        if state["mode"] == "fixed" and self.mode == "ste":
            self.fix(project=False)

    def record(self, geometry, final_epochs):
        """The checkpoint's "nm0" entry."""
        record = {"density": self.density, "budget": self.budgets, "method": self.method, "layers": self.layers,
                  "srste_decay": self.decay if self.method == "srste" else None,
                  "final_epochs": final_epochs if self.method == "srste" else 0, "geometry": geometry}
        if self.sub is not None:                            # only then: plain --nm0 records stay as P0.3 wrote them
            record.update(group=self.group, sub=self.sub, block_budget=self.block_budget)
        return record


def train_step(model, images, labels, criterion, optimizer, scheduler, masks=(), nm0=None):
    """One SGD step; then the --prune masks and the --nm0 masks (fixed: applied; SR-STE: recomputed)."""
    optimizer.zero_grad()
    loss = criterion(model(images), labels)
    loss.backward()
    if nm0 is not None:
        nm0.before_step()
    optimizer.step()
    scheduler.step()
    with torch.no_grad():
        for m, mask in zip(weighted_layers(model), masks):
            m.weight.mul_(mask)
    if nm0 is not None:
        nm0.after_step()
    return loss.item()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--arch", choices=sorted(CONFIGS), default="vgg16_narrow")
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--lr", type=float, default=0.1, help="peak learning rate of the one-cycle schedule")
    parser.add_argument("--out", help="checkpoint (default doc/demo_notebooks/cifar10_<arch>_model.pth)")
    parser.add_argument("--resume", action="store_true", help="go on from <out stem>.last.pth")
    parser.add_argument("--init", help="fine-tune: start from this checkpoint of this script (its bn_state_dict)")
    parser.add_argument("--prune", type=float, default=0.0,
                        help="fraction of the weights of every Conv / Dense layer set to 0 (smallest |w| per layer, "
                             "kept 0 while training)")
    parser.add_argument("--act-sparsity", type=float, default=0.0,
                        help="at least this fraction of every channel's ReLU outputs 0: a fixed per-channel threshold "
                             "before the ReLU (folded into the bias); the batch normalization's scale and shift stay "
                             "fixed while training so that the network cannot undo it")
    parser.add_argument("--nm0", type=float, help="column-bounded weights (N:M0): density 0.5 or 0.25 per PE column")
    parser.add_argument("--nm0-geometry", help="JSON of tools/nm0_geometry.py (K, M0 per conv); needed with --nm0")
    parser.add_argument("--nm0-layers", default="1-12", help="convs the rule applies to (default 1-12)")
    parser.add_argument("--nm0-method", choices=("fixed", "srste"), default="fixed",
                        help="fixed mask of the --init network, or SR-STE (mask recomputed every step)")
    parser.add_argument("--srste-decay", type=float, default=2e-4,
                        help="SR-STE: lambda of the (1 - M) w term added to the gradient (default 2e-4)")
    parser.add_argument("--nm0-final-epochs", type=int, default=2,
                        help="SR-STE: epochs with the fixed mask after --epochs (default 2)")
    parser.add_argument("--nm0-sub", type=int,
                        help="blocks of this many positions per column, each keeping its last position and "
                             "density * sub - 1 others (control nm50_sub4_ft: 4); channel group: channels per group")
    parser.add_argument("--nm0-group", choices=("column", "channel"), default="column",
                        help="channel: control only, not the hardware rule (density * sub of every sub = 4 "
                             "consecutive input channels, NVIDIA's 2:4)")
    args = parser.parse_args(argv)
    if args.epochs == 0 and not args.init:
        parser.error("--epochs 0 needs --init (prune / threshold a trained network without training)")
    if args.nm0 is not None:
        if args.prune > 0:
            parser.error("--nm0 and --prune exclude each other")
        if not args.nm0_geometry:
            parser.error("--nm0 needs --nm0-geometry (JSON of tools/nm0_geometry.py)")
        if not args.init:
            parser.error("--nm0 needs --init (the masks come from a trained network)")
        if args.nm0_final_epochs < 0:
            parser.error("--nm0-final-epochs must be at least 0")
    out = args.out or os.path.join(REPO, "doc", "demo_notebooks", f"cifar10_{args.arch}_model.pth")
    last = os.path.splitext(out)[0] + ".last.pth"          # also ignored by git (*.pth)

    from open_eye import data_create
    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    x_train, y_train = data_create.cifar10_images("train", range(50000))
    x_test, y_test = data_create.cifar10_images("test", range(10000))
    x_train, x_test = torch.from_numpy(x_train), torch.from_numpy(x_test)
    y_train, y_test = torch.from_numpy(y_train.astype(np.int64)), torch.from_numpy(y_test.astype(np.int64))

    model = CifarVGG(args.arch, batch_norm=True)
    if args.init:
        model.load_state_dict(torch.load(args.init, map_location="cpu")["bn_state_dict"])
    masks = prune_masks(model, args.prune) if args.prune > 0 else []
    nm0, geometry, final_epochs = None, None, 0
    if args.nm0 is not None:
        geometry = read_nm0_geometry(args.nm0_geometry, model)
        layers = parse_layers(args.nm0_layers, len(geometry["convs"]))
        nm0 = NM0(model, geometry, layers, args.nm0, args.nm0_method, args.srste_decay, args.nm0_sub,
                  args.nm0_group)
        final_epochs = args.nm0_final_epochs if args.nm0_method == "srste" and args.epochs > 0 else 0
    epochs = args.epochs + final_epochs                     # SR-STE: then the fixed-mask epochs
    shifts = []
    if args.act_sparsity > 0:
        shifts = activation_shifts(model, x_train[:500], args.act_sparsity)
        install_shifts(model, shifts)
        for m in model.features:
            if isinstance(m, nn.BatchNorm2d):
                m.weight.requires_grad_(False)
                m.bias.requires_grad_(False)
    if args.init:
        rule = ""
        if nm0 is not None:
            shape = (f"{nm0.group} groups of {nm0.sub}, keep {nm0.block_budget}" if nm0.group == "channel" else
                     f"budget {nm0.budgets[0]}" + (f", blocks of {nm0.sub} keep {nm0.block_budget}" if nm0.sub else ""))
            rule = f", nm0 {args.nm0:.2f} ({args.nm0_method}, convs {args.nm0_layers}, {shape})"
        print(f"{args.arch}: from {os.path.basename(args.init)}, prune {args.prune:.2f}{rule}, act sparsity "
              f"{args.act_sparsity:.2f}: test accuracy before training {accuracy(model, x_test, y_test):.2f} %",
              flush=True)
    criterion = nn.CrossEntropyLoss()
    optimizer = torch.optim.SGD([p for p in model.parameters() if p.requires_grad], lr=args.lr, momentum=0.9,
                                nesterov=True, weight_decay=5e-4)
    steps = (len(x_train) + BATCH - 1) // BATCH
    scheduler = torch.optim.lr_scheduler.OneCycleLR(optimizer, max_lr=args.lr, epochs=max(epochs, 1),
                                                    steps_per_epoch=steps)
    generator = torch.Generator().manual_seed(args.seed)
    first, history = 1, []
    if args.resume:
        state = torch.load(last, map_location="cpu")
        model.load_state_dict(state["model"])
        optimizer.load_state_dict(state["optimizer"])
        scheduler.load_state_dict(state["scheduler"])
        generator.set_state(state["generator"])
        torch.set_rng_state(state["torch_rng"])
        if nm0 is not None:
            nm0.load_state_dict(state["nm0"])
        first, history = state["epoch"] + 1, list(state["history"])
        print(f"resumed {last} after epoch {state['epoch']}", flush=True)
    for epoch in range(first, epochs + 1):
        if nm0 is not None and nm0.mode == "ste" and epoch > args.epochs:
            nm0.fix()                                       # SR-STE done: final projection, fixed mask
            print(f"{args.arch}: SR-STE mask fixed after epoch {args.epochs}: test accuracy "
                  f"{accuracy(model, x_test, y_test):.2f} %", flush=True)
        start = time.time()
        model.train()
        order = torch.randperm(len(x_train), generator=generator)
        total = 0.0
        for i in range(0, len(x_train), BATCH):
            idx = order[i:i + BATCH]
            total += train_step(model, augment(x_train[idx], generator), y_train[idx], criterion, optimizer,
                                scheduler, masks, nm0) * len(idx)
        history.append(accuracy(model, x_test, y_test))
        print(f"{args.arch}: epoch {epoch}, loss {total / len(x_train):.4f}, test accuracy {history[-1]:.2f} %, "
              f"{time.time() - start:.0f} s", flush=True)
        state = {"model": model.state_dict(), "optimizer": optimizer.state_dict(),
                 "scheduler": scheduler.state_dict(), "generator": generator.get_state(),
                 "torch_rng": torch.get_rng_state(), "epoch": epoch, "history": history}
        if nm0 is not None:
            state["nm0"] = nm0.state_dict()
        torch.save(state, last)
    if nm0 is not None and nm0.mode == "ste":
        nm0.fix()
    model.eval()
    if not history:
        history.append(accuracy(model, x_test, y_test))
    folded = fold_with_shifts(model, shifts)
    folded_accuracy = accuracy(folded, x_test, y_test)
    record = {"epoch": epochs, "arch": args.arch, "dataset": "cifar10",
              "model_state_dict": folded.state_dict(), "bn_state_dict": model.state_dict(),
              "test_accuracy": folded_accuracy, "history": history, "seed": args.seed,
              "init": os.path.basename(args.init) if args.init else None, "prune": args.prune,
              "act_sparsity": args.act_sparsity, "act_shift": [t.tolist() for t in shifts],
              "weight_zero_fraction": zero_fraction(folded)}
    rule = ""
    if nm0 is not None:
        violating = nm0.violations(folded)
        if any(violating):
            raise RuntimeError(f"--nm0: {nm0.unit} over the budget after folding, conv " +
                               ", ".join(f"{i}: {100 * v:.2f} %" for i, v in zip(nm0.layers, violating) if v))
        record["nm0"] = nm0.record(geometry, final_epochs)
        convs = [m for m in folded.features if isinstance(m, nn.Conv2d)]
        zeros = sum(int((convs[i].weight == 0).sum()) for i in nm0.layers)
        rule = (f", N:M0 {args.nm0:.2f} on convs {args.nm0_layers}: 0 {nm0.unit} over the budget, "
                f"{100 * zeros / sum(convs[i].weight.numel() for i in nm0.layers):.1f} % of their weights 0")
    torch.save(record, out)
    print(f"saved {out} (test accuracy {history[-1]:.2f} %, batch normalization folded {folded_accuracy:.2f} %, "
          f"weights 0: {100 * zero_fraction(folded):.1f} %{rule})")


if __name__ == "__main__":
    main()
