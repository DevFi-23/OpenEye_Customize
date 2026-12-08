# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""The CIFAR-10 VGG models of models/cifar_vgg.py and their way into the toolchain (doc/experiments/
2026-12-08_vgg16_narrow.md): batch normalization folding, the checkpoint loader models/trained_models.py,
data_create.dataset_images, and onnx2model on the folded VGG16-narrow (17 hardware layers, every conv with its ReLU,
3 input channels padded to 4). Python only, no RTL; no download (the CIFAR-10 test runs only when the tf.keras cache
already holds the dataset)."""
import os
import sys

import numpy as np
import pytest

os.environ.setdefault("CUDA_VISIBLE_DEVICES", "-1")
torch = pytest.importorskip("torch")

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir)
sys.path.insert(0, os.path.join(REPO, "models"))
from cifar_vgg import CifarVGG, fold_batchnorm, load_cifar_vgg  # noqa: E402
from trained_models import load_trained  # noqa: E402
from open_eye import data_create  # noqa: E402

CIFAR_CACHE = os.path.expanduser(os.path.join("~", ".keras", "datasets", "cifar-10-batches-py-target"))


def trained_like(seed=0):
    """A VGG16-narrow with batch normalization whose statistics and affine parameters are not the identity (as after
    training), in eval mode."""
    torch.manual_seed(seed)
    model = CifarVGG("vgg16_narrow", batch_norm=True)
    with torch.no_grad():
        for m in model.features:
            if isinstance(m, torch.nn.BatchNorm2d):
                m.running_mean.uniform_(-0.5, 0.5)
                m.running_var.uniform_(0.2, 3.0)
                m.weight.uniform_(0.5, 1.5)
                m.bias.uniform_(-0.3, 0.3)
    return model.eval()


def test_vgg16_narrow_layers():
    plain = CifarVGG("vgg16_narrow", batch_norm=False)
    convs = [m for m in plain.features if isinstance(m, torch.nn.Conv2d)]
    pools = [m for m in plain.features if isinstance(m, torch.nn.MaxPool2d)]
    assert [c.out_channels for c in convs] == [32, 32] + [64] * 11
    assert all(c.kernel_size == (3, 3) and c.padding == (1, 1) and c.stride == (1, 1) for c in convs)
    assert len(pools) == 3
    assert (plain.classifier.in_features, plain.classifier.out_features) == (4 * 4 * 64, 10)
    assert not any(isinstance(m, torch.nn.BatchNorm2d) for m in plain.features)
    assert sum(isinstance(m, torch.nn.BatchNorm2d) for m in CifarVGG().features) == 13
    with pytest.raises(ValueError):
        CifarVGG("vgg16")


def test_fold_batchnorm_computes_the_same():
    model = trained_like()
    folded = fold_batchnorm(model)
    assert not any(isinstance(m, torch.nn.BatchNorm2d) for m in folded.features)
    x = torch.randn(4, 3, 32, 32)
    with torch.no_grad():
        assert torch.allclose(model(x), folded(x), atol=1e-4, rtol=1e-4)


def test_fold_without_batchnorm_is_a_copy():
    torch.manual_seed(1)
    plain = CifarVGG(batch_norm=False).eval()
    folded = fold_batchnorm(plain)
    x = torch.randn(2, 3, 32, 32)
    with torch.no_grad():
        assert torch.equal(plain(x), folded(x))
    folded.features[0].weight.data.zero_()
    assert plain.features[0].weight.abs().sum() > 0                    # not the same tensors


def test_load_trained_cifar_checkpoint(tmp_path):
    folded = fold_batchnorm(trained_like(2))
    path = tmp_path / "cifar.pth"
    torch.save({"arch": "vgg16_narrow", "dataset": "cifar10", "model_state_dict": folded.state_dict(), "epoch": 1,
                "test_accuracy": 0.0}, path)
    model, checkpoint, dataset = load_trained(str(path))
    assert isinstance(model, CifarVGG) and not model.batch_norm and not model.training
    assert dataset == "cifar10" and checkpoint["arch"] == "vgg16_narrow"
    x = torch.randn(2, 3, 32, 32)
    with torch.no_grad():
        assert torch.equal(model(x), folded(x))
    assert load_cifar_vgg(str(path))[0].arch == "vgg16_narrow"


def test_load_trained_unknown_arch(tmp_path):
    path = tmp_path / "other.pth"
    torch.save({"arch": "resnet20", "model_state_dict": {}}, path)
    with pytest.raises(ValueError, match="resnet20"):
        load_trained(str(path))


def test_load_trained_mnist_checkpoint(tmp_path):
    """A checkpoint without "arch" (the original MNIST one and models/train_mnist.py's) stays the MNIST net."""
    from mnist_conv_net import SimpleMNISTConvNet
    torch.manual_seed(3)
    net = SimpleMNISTConvNet()
    path = tmp_path / "mnist.pth"
    torch.save({"epoch": 1, "model_state_dict": net.state_dict(), "test_accuracy": 0.0}, path)
    model, checkpoint, dataset = load_trained(str(path))
    assert isinstance(model, SimpleMNISTConvNet) and dataset == "mnist"
    assert checkpoint.get("activation", "relu") == "relu"


def test_dataset_images_names():
    with pytest.raises(ValueError, match="imagenet"):
        data_create.dataset_images("imagenet", "test", [0])
    images, labels = data_create.dataset_images("mnist", "test", [0, 1])
    assert images.shape == (2, 1, 28, 28) and list(labels) == [7, 2]


@pytest.mark.skipif(not os.path.isdir(CIFAR_CACHE), reason="CIFAR-10 not in the tf.keras cache (no download in tests)")
def test_cifar10_images():
    images, labels = data_create.dataset_images("cifar10", "test", [0, 1, 2])
    assert images.shape == (3, 3, 32, 32) and images.dtype == np.float32
    assert list(labels) == [3, 8, 8]                                   # cat, ship, ship
    raw = (images * np.asarray(data_create.CIFAR10_STD)[None, :, None, None]
           + np.asarray(data_create.CIFAR10_MEAN)[None, :, None, None]) * 255.0
    assert np.allclose(raw, np.rint(raw), atol=1e-3) and raw.min() > -0.5 and raw.max() < 255.5


def test_onnx2model_vgg16_narrow(tmp_path, monkeypatch):
    """The folded VGG16-narrow through onnx2model (static quantization) and LayerParameters on the platform of the
    model runs: 13 Conv with ReLU, 3 max pools, Dense 1024 -> 10, layer 0 padded to 4 channels."""
    sys.path.insert(0, os.path.join(REPO, "test"))
    import test_onnx_model_flow as flow
    from open_eye import onnx2model as o2m
    from open_eye import open_eye_parameters as oep
    for key, value in flow.PLATFORM.items():
        monkeypatch.setenv(key, value)
    monkeypatch.chdir(tmp_path)                                         # onnx2model writes its .onnx files here
    calibration = np.random.default_rng(0).standard_normal((8, 3, 32, 32)).astype(np.float32)
    model = o2m.get_model(fold_batchnorm(trained_like(4)), calibration)
    assert len(model) == 17
    assert [layer.type for layer in model].count("conv2d") == 13 and model[-1].type == "dense"
    assert [n for n, layer in enumerate(model) if layer.type == "pooling2d"] == [2, 5, 9]
    assert all(layer.has_relu for layer in model if layer.type == "conv2d") and not model[-1].has_relu
    assert model[-1].in_features == 1024 and model[-1].filters == 10
    params = oep.get_oep(1)
    model, lps = flow.build_layers(model, params)
    assert model[0].pad_channels == 1 and lps[0].channels == 4
    assert [str(p.layer_name) for p in lps].count("Convolution2D") == 13
    assert [lps[n].act_min for n in range(16) if str(lps[n].layer_name) == "Convolution2D"] == [0] * 13
