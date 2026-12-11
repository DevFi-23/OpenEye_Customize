"""train_cifar.py [--arch vgg16_narrow] [--epochs N] [--seed S] [--lr LR] [--out FILE] [--resume]
                [--init CKPT [--prune F] [--act-sparsity S]]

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
"""
import argparse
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


def main():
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
    args = parser.parse_args()
    if args.epochs == 0 and not args.init:
        parser.error("--epochs 0 needs --init (prune / threshold a trained network without training)")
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
    shifts = []
    if args.act_sparsity > 0:
        shifts = activation_shifts(model, x_train[:500], args.act_sparsity)
        install_shifts(model, shifts)
        for m in model.features:
            if isinstance(m, nn.BatchNorm2d):
                m.weight.requires_grad_(False)
                m.bias.requires_grad_(False)
    if args.init:
        print(f"{args.arch}: from {os.path.basename(args.init)}, prune {args.prune:.2f}, act sparsity "
              f"{args.act_sparsity:.2f}: test accuracy before training {accuracy(model, x_test, y_test):.2f} %",
              flush=True)
    criterion = nn.CrossEntropyLoss()
    optimizer = torch.optim.SGD([p for p in model.parameters() if p.requires_grad], lr=args.lr, momentum=0.9,
                                nesterov=True, weight_decay=5e-4)
    steps = (len(x_train) + BATCH - 1) // BATCH
    scheduler = torch.optim.lr_scheduler.OneCycleLR(optimizer, max_lr=args.lr, epochs=max(args.epochs, 1),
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
        first, history = state["epoch"] + 1, list(state["history"])
        print(f"resumed {last} after epoch {state['epoch']}", flush=True)
    for epoch in range(first, args.epochs + 1):
        start = time.time()
        model.train()
        order = torch.randperm(len(x_train), generator=generator)
        total = 0.0
        for i in range(0, len(x_train), BATCH):
            idx = order[i:i + BATCH]
            optimizer.zero_grad()
            loss = criterion(model(augment(x_train[idx], generator)), y_train[idx])
            loss.backward()
            optimizer.step()
            scheduler.step()
            with torch.no_grad():
                for m, mask in zip(weighted_layers(model), masks):
                    m.weight.mul_(mask)
            total += loss.item() * len(idx)
        history.append(accuracy(model, x_test, y_test))
        print(f"{args.arch}: epoch {epoch}, loss {total / len(x_train):.4f}, test accuracy {history[-1]:.2f} %, "
              f"{time.time() - start:.0f} s", flush=True)
        torch.save({"model": model.state_dict(), "optimizer": optimizer.state_dict(),
                    "scheduler": scheduler.state_dict(), "generator": generator.get_state(),
                    "torch_rng": torch.get_rng_state(), "epoch": epoch, "history": history}, last)
    model.eval()
    if not history:
        history.append(accuracy(model, x_test, y_test))
    folded = fold_with_shifts(model, shifts)
    folded_accuracy = accuracy(folded, x_test, y_test)
    torch.save({"epoch": args.epochs, "arch": args.arch, "dataset": "cifar10",
                "model_state_dict": folded.state_dict(), "bn_state_dict": model.state_dict(),
                "test_accuracy": folded_accuracy, "history": history, "seed": args.seed,
                "init": os.path.basename(args.init) if args.init else None, "prune": args.prune,
                "act_sparsity": args.act_sparsity, "act_shift": [t.tolist() for t in shifts],
                "weight_zero_fraction": zero_fraction(folded)}, out)
    print(f"saved {out} (test accuracy {history[-1]:.2f} %, batch normalization folded {folded_accuracy:.2f} %, "
          f"weights 0: {100 * zero_fraction(folded):.1f} %)")


if __name__ == "__main__":
    main()
