"""train_cifar.py [--arch vgg16_narrow] [--epochs N] [--seed S] [--out FILE] [--resume]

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


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--arch", choices=sorted(CONFIGS), default="vgg16_narrow")
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--lr", type=float, default=0.1, help="peak learning rate of the one-cycle schedule")
    parser.add_argument("--out", help="checkpoint (default doc/demo_notebooks/cifar10_<arch>_model.pth)")
    parser.add_argument("--resume", action="store_true", help="go on from <out stem>.last.pth")
    args = parser.parse_args()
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
    criterion = nn.CrossEntropyLoss()
    optimizer = torch.optim.SGD(model.parameters(), lr=args.lr, momentum=0.9, nesterov=True, weight_decay=5e-4)
    steps = (len(x_train) + BATCH - 1) // BATCH
    scheduler = torch.optim.lr_scheduler.OneCycleLR(optimizer, max_lr=args.lr, epochs=args.epochs,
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
            total += loss.item() * len(idx)
        history.append(accuracy(model, x_test, y_test))
        print(f"{args.arch}: epoch {epoch}, loss {total / len(x_train):.4f}, test accuracy {history[-1]:.2f} %, "
              f"{time.time() - start:.0f} s", flush=True)
        torch.save({"model": model.state_dict(), "optimizer": optimizer.state_dict(),
                    "scheduler": scheduler.state_dict(), "generator": generator.get_state(),
                    "torch_rng": torch.get_rng_state(), "epoch": epoch, "history": history}, last)
    model.eval()
    folded = fold_batchnorm(model)
    folded_accuracy = accuracy(folded, x_test, y_test)
    torch.save({"epoch": args.epochs, "arch": args.arch, "dataset": "cifar10",
                "model_state_dict": folded.state_dict(), "bn_state_dict": model.state_dict(),
                "test_accuracy": folded_accuracy, "history": history, "seed": args.seed}, out)
    print(f"saved {out} (test accuracy {history[-1]:.2f} %, batch normalization folded {folded_accuracy:.2f} %)")


if __name__ == "__main__":
    main()
