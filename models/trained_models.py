"""The trained checkpoints the OpenEye testbench runs (OPENEYE_MODEL_WEIGHTS, USE_RANDOM_VALUES=0): the network and
the dataset of a checkpoint.

  * models/train_mnist.py checkpoints and the original doc/demo_notebooks/mnist_unquantized_model.pth (no "arch"):
    mnist_conv_net.SimpleMNISTConvNet with the checkpoint's activation, MNIST;
  * models/train_cifar.py checkpoints ("arch" one of cifar_vgg.CONFIGS, "dataset" "cifar10"): cifar_vgg.CifarVGG with
    the batch normalization folded, CIFAR-10.
Run with this directory on sys.path (the testbench appends it)."""
import torch


def load_trained(path):
    """(model in eval mode, checkpoint, dataset name for open_eye.data_create.dataset_images)."""
    checkpoint = torch.load(path, map_location="cpu")
    arch = checkpoint.get("arch")
    if arch is None:
        from train_mnist import load_activation_model
        model, checkpoint = load_activation_model(path)
        return model, checkpoint, "mnist"
    from cifar_vgg import CONFIGS, load_cifar_vgg
    if arch not in CONFIGS:
        raise ValueError(f"{path}: arch {arch!r} is not one of {sorted(CONFIGS)}")
    model, checkpoint = load_cifar_vgg(path)
    return model, checkpoint, checkpoint.get("dataset", "cifar10")
