# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""VGG-style CIFAR-10 networks the OpenEye toolchain can run (models/train_cifar.py trains them).

The layers are the ones the hardware pipeline computes (onnx2model.check_supported_graph): 3 x 3 convolutions with
padding 1 (TensorFlow "same"), each with a fused ReLU, 2 x 2 max pooling with stride 2, and a final Dense layer on the
flattened map (no global average pooling, no residual additions). Training uses batch normalization after every
convolution; fold_batchnorm folds it into the convolution's weights and bias, so the exported graph has no
BatchNormalization node (onnx2model would refuse it, bug #43).

CONFIGS (numbers = filters of a 3 x 3 conv, "M" = 2 x 2 max pool):
  vgg16_narrow  VGG16's 13 convolutions with at most 64 filters (32, 32, 64 ...) and three pools at 32, 16 and 8 pixels
                (pooling an input 4 or 2 pixels wide was bug #27, a pool at 4 x 4 would leave 2 x 2): Dense 4 x 4 x 64 =
                1024 -> 10. The model of doc/experiments/2026-12-05_vgg16_capacity (vgg16_cifar_narrow): every
                toolchain check passes with the MNIST platform's QUANT_AMOUNT 64.
"""
import torch
import torch.nn as nn

CONFIGS = {
    "vgg16_narrow": [32, 32, "M", 64, 64, "M", 64, 64, 64, "M", 64, 64, 64, 64, 64, 64],
}


class CifarVGG(nn.Module):
    """Conv 3 x 3 (padding 1) [+ BatchNorm] + ReLU per number of the config, MaxPool 2 x 2 per "M", Flatten, Dense."""

    def __init__(self, arch="vgg16_narrow", batch_norm=True, in_channels=3, classes=10, size=32):
        super().__init__()
        if arch not in CONFIGS:
            raise ValueError(f"arch {arch!r} is not one of {sorted(CONFIGS)}")
        self.arch, self.batch_norm = arch, batch_norm
        layers, channels = [], in_channels
        for item in CONFIGS[arch]:
            if item == "M":
                layers.append(nn.MaxPool2d(2, 2))
                size //= 2
                continue
            layers.append(nn.Conv2d(channels, item, kernel_size=3, padding=1))
            if batch_norm:
                layers.append(nn.BatchNorm2d(item))
            layers.append(nn.ReLU())
            channels = item
        self.features = nn.Sequential(*layers)
        self.classifier = nn.Linear(channels * size * size, classes)

    def forward(self, x):
        x = self.features(x)
        return self.classifier(torch.flatten(x, 1))


def fold_batchnorm(model):
    """The model without batch normalization: each BatchNorm2d (running statistics, eval mode) folded into the
    convolution before it, w' = w * g / sqrt(var + eps), b' = (b - mean) * g / sqrt(var + eps) + beta, so both compute
    the same in eval mode. A model without batch normalization comes back as a copy."""
    plain = CifarVGG(model.arch, batch_norm=False, in_channels=model.features[0].in_channels,
                     classes=model.classifier.out_features)
    convs = [m for m in plain.features if isinstance(m, nn.Conv2d)]
    source = list(model.features)
    k = 0
    with torch.no_grad():
        for i, m in enumerate(source):
            if not isinstance(m, nn.Conv2d):
                continue
            w, b = m.weight.clone(), m.bias.clone()
            bn = source[i + 1] if i + 1 < len(source) and isinstance(source[i + 1], nn.BatchNorm2d) else None
            if bn is not None:
                factor = bn.weight / torch.sqrt(bn.running_var + bn.eps)
                w = w * factor[:, None, None, None]
                b = (b - bn.running_mean) * factor + bn.bias
            convs[k].weight.copy_(w)
            convs[k].bias.copy_(b)
            k += 1
        plain.classifier.load_state_dict(model.classifier.state_dict())
    return plain.eval()


def load_cifar_vgg(path):
    """The folded (batch-normalization-free) model of a models/train_cifar.py checkpoint, in eval mode, and the
    checkpoint."""
    checkpoint = torch.load(path, map_location="cpu")
    model = CifarVGG(checkpoint["arch"], batch_norm=False)
    model.load_state_dict(checkpoint["model_state_dict"])
    model.eval()
    return model, checkpoint
