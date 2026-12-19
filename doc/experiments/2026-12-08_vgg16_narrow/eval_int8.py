# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""eval_int8.py <checkpoint> [N]: a trained checkpoint (models/trained_models.load_trained, e.g. the CIFAR-10
VGG16-narrow of models/train_cifar.py) as the OpenEye hardware computes it, Python only, no RTL
(doc/experiments/2026-12-08_vgg16_narrow.md, steps P2 and P3).

Builds the model as OpenEye_FPGA_tb with OPENEYE_MODEL_WEIGHTS does (onnx2model static quantization calibrated on
OPENEYE_CALIBRATION_IMAGES training images (default 200, as the testbench), LayerParameters with the channel padding,
DRAMContents) on the MNIST / VGG16-narrow platform of the model runs (test_onnx_model_flow.PLATFORM: 2 x 2 clusters,
QUANT_AMOUNT 64, DATA_PSUM_BITWIDTH 20) and runs test images 0..N-1 (default 10000) through a numpy model of the
integer arithmetic for any chain of Conv 3 x 3 (padding 1) / 2 x 2 MaxPool / Dense layers: psum = bias + sum of the
DRAM weights x activations (exact: float32 when every partial sum is at most 2^24, else float64), floor(mant * psum / 2^shift), clamp [act_min, 127], max
pooling, Dense in the hardware's input order; the last layer gives its psums. The numpy model is first checked equal
to the testbench reference (tum.collect_results, every layer's psums and outputs) on test images 0 and 1.

Reports: accuracy of the float model (batch normalization folded), ONNX Runtime's int8 model and the hardware
arithmetic with exact psums and with psums wrapped to DATA_PSUM_BITWIDTH bits (the RTL's accumulators wrap, nothing
saturates); per compute layer the largest |psum| (with bias), the share of outputs and of images with a psum outside
the 20-bit range, the zero fraction of the layer's input (what zero skipping uses). Writes eval_<N>.json next to this
script (or --json PATH); --check K checks K images against the testbench reference (default 2). Also the weight zeros
of the int8 model and the zeros of the compute layers' inputs after layer 0, MAC-weighted (2026-12-10, sparsity sweep).
Run from the repository root:
  venv/bin/python doc/experiments/2026-12-08_vgg16_narrow/eval_int8.py doc/demo_notebooks/cifar10_vgg16_narrow_model.pth
"""
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, *[os.pardir] * 3))
sys.path[:0] = [os.path.join(REPO, "test"), os.path.join(REPO, "models")]
os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
import test_onnx_model_flow as flow  # noqa: E402
for key, value in flow.PLATFORM.items():
    os.environ[key] = value
import onnx  # noqa: E402
import onnxruntime as ort  # noqa: E402
import torch  # noqa: E402
from open_eye import DRAM, data_create, onnx2model as o2m, open_eye_parameters as oep  # noqa: E402
from trained_models import load_trained  # noqa: E402

BATCH = 250


def build(checkpoint, round_relu=False):
    work = os.path.join(REPO, "test", ".temp", "eval_int8_" + os.path.splitext(os.path.basename(checkpoint))[0])
    os.makedirs(work, exist_ok=True)
    cwd = os.getcwd()
    os.chdir(work)                                          # onnx2model writes its .onnx files into the cwd
    try:
        net, ckpt, dataset = load_trained(checkpoint)
        calibration, _ = data_create.dataset_images(
            dataset, "train", range(int(os.environ.get("OPENEYE_CALIBRATION_IMAGES", "200"))))
        model = o2m.get_model(net, calibration)
        if round_relu:
            # requantize the ReLU layers to nearest (act_round: the quantizer adds 2^(shift-1) before the shift, in
            # every activation mode of the RTL; onnx2model sets it only for Leaky ReLU, SiLU, hard-swish)
            for layer in model:
                if getattr(layer, "has_relu", False):
                    layer.activation_round = True
        params = oep.get_oep(1)
        model, lps = flow.build_layers(model, params)
        graph = onnx.load("simple_mnist_convnet_int8.onnx")
    finally:
        os.chdir(cwd)
    return net, ckpt, dataset, model, lps, params, graph


class Hardware:
    """numpy model of the integer arithmetic, batched over images: x [image][channel][row][column]."""

    def __init__(self, model, lps, dram, psum_bits=None):
        self.model, self.lps, self.psum_bits = model, lps, psum_bits
        self.kinds = [str(p.layer_name) for p in lps]
        self.W, self.B, self.order = {}, {}, {}
        for n, kind in enumerate(self.kinds):
            if kind == "Pooling":
                continue
            self.W[n] = np.array(dram.weights[n], dtype=np.float64)    # conv [c][f][a][b], Dense [f][k]
            # float32 is exact when every partial sum is an integer of at most 2^24: terms x 128 x 128 (int8
            # operands), so use it then (about twice as fast), float64 otherwise
            terms = self.W[n].shape[0] * 9 if kind != "Dense" else self.W[n].shape[1]
            if terms * 128 * 128 <= 1 << 24:
                self.W[n] = self.W[n].astype(np.float32)
            self.B[n] = np.array(dram.bias[n], dtype=np.int64)
            if kind == "Dense":
                self.order[n] = np.asarray(DRAM.DRAMContents.dense_input_order(lps, n, model[n]))
            else:
                assert self.W[n].shape[2:] == (3, 3), f"layer {n}: kernel {self.W[n].shape[2:]}, not 3 x 3"
        self.channels = self.W[0].shape[0]                         # with the padding channel(s) of layer 0

    def wrap(self, psum):
        if self.psum_bits is None:
            return psum
        half = 1 << (self.psum_bits - 1)
        return ((psum + half) & ((1 << self.psum_bits) - 1)) - half

    def activate(self, psum, n):
        p = self.lps[n]
        mant, shift = p.quantize[0]
        assert all(list(q) == [mant, shift] for q in p.quantize[:p.filters]), "one quantizer per layer expected"
        half = (1 << (shift - 1)) if getattr(p, "act_round", False) and shift > 0 else 0
        return np.clip((mant * psum + half) >> shift, p.act_min, 127)

    def conv(self, x, n):
        N, C, X, Y = x.shape
        w = self.W[n]
        pad = np.zeros((N, C, X + 2, Y + 2), w.dtype)
        pad[:, :, 1:-1, 1:-1] = x
        acc = np.zeros((N, X, Y, w.shape[1]), w.dtype)
        for i in range(3):
            for j in range(3):
                acc += np.tensordot(pad[:, :, i:i + X, j:j + Y], w[:, :, j, i], axes=([1], [0]))
        return np.rint(acc).astype(np.int64).transpose(0, 3, 1, 2) + self.B[n][None, :, None, None]

    def run(self, x0):
        """x0: int8 layer-0 input [image][channel][row][column] (its own channels). Returns the last layer's psums
        and per layer (psum or pooling output, activated output)."""
        N, C, X, Y = x0.shape
        x = np.zeros((N, self.channels, X, Y), np.int64)
        x[:, :C] = x0                                            # padding channels: zero activations
        layers = []
        for n, kind in enumerate(self.kinds):
            inp = x
            if kind == "Pooling":
                x = x.reshape(N, x.shape[1], x.shape[2] // 2, 2, x.shape[3] // 2, 2).max(axis=(3, 5))
                layers.append((inp, x, x))
                continue
            if kind == "Dense":
                flat = x.reshape(N, -1)[:, self.order[n]]
                psum = np.rint(flat.astype(self.W[n].dtype) @ self.W[n].T).astype(np.int64) + self.B[n][None]
            else:
                psum = self.conv(x, n)
            wrapped = self.wrap(psum)
            x = wrapped if n == len(self.kinds) - 1 else self.activate(wrapped, n)
            layers.append((inp, psum, x))
        return x, layers


def check_against_reference(model, lps, params, hw, images):
    """The numpy model equals the testbench reference, every layer (psums and activated outputs), on these images."""
    for i in range(len(images)):
        t = time.time()
        _, ref = flow.reference(model, lps, params, images[i])
        out, layers = hw.run(o2m.quantize_input(model, images[i:i + 1]))
        for n, (_, psum, act) in enumerate(layers):
            r = np.asarray(ref[n]).reshape(-1)
            mine = (psum if str(lps[n].layer_name) != "Pooling" else act)[0]
            assert r.size == mine.size, f"image {i} layer {n}: reference {r.size} values, numpy {mine.size}"
            assert (np.sort(r) == np.sort(mine.reshape(-1))).all(), f"image {i} layer {n}: values differ"
            assert (r == mine.reshape(-1)).all(), f"image {i} layer {n}: same values, other order"
            if (n, "out") in ref:
                nxt = n + 1
                want = np.asarray(ref[(n, "out")])
                got = act[0] if str(lps[nxt].layer_name) != "Dense" else \
                    act[0].reshape(-1)[hw.order[nxt]] if str(lps[n].layer_name) != "Dense" else act[0]
                assert (want.reshape(-1) == np.asarray(got).reshape(-1)).all(), f"image {i} layer {n}: output differs"
        assert (out[0] == np.asarray(ref[len(lps) - 1]).reshape(-1)).all()
        print(f"  image {i}: numpy model == testbench reference, {len(lps)} layers ({time.time() - t:.0f} s)",
              flush=True)


def main():
    import argparse
    parser = argparse.ArgumentParser(description="trained checkpoint as the OpenEye hardware computes it")
    parser.add_argument("checkpoint")
    parser.add_argument("count", nargs="?", type=int, default=10000, help="test images 0..count-1 (default 10000)")
    parser.add_argument("--check", type=int, default=2, help="images checked against the testbench reference (2)")
    parser.add_argument("--json", help="result file (default eval_<checkpoint>_<count>.json next to this script)")
    parser.add_argument("--round-relu", action="store_true",
                        help="ReLU layers requantize to nearest (act_round) instead of the floor; since 2026-12-11 "
                             "onnx2model rounds every Conv / Dense by default, so this only matters with "
                             "OPENEYE_ACT_ROUND=0")
    args = parser.parse_args()
    checkpoint = os.path.abspath(args.checkpoint)           # build() changes the working directory
    count = args.count
    net, ckpt, dataset, model, lps, params, graph = build(checkpoint, args.round_relu)
    images, labels = data_create.dataset_images(dataset, "test", range(count))
    dram, _ = flow.reference(model, lps, params, images[0])
    exact = Hardware(model, lps, dram)
    wrapped = Hardware(model, lps, dram, params.DATA_PSUM_BITWIDTH)
    print(f"{checkpoint}: {ckpt.get('arch')} on {dataset}, {len(lps)} layers {[str(p.layer_name) for p in lps]}, "
          f"layer 0 padded to {exact.channels} channels", flush=True)
    check_against_reference(model, lps, params, exact, images[:args.check])

    session = ort.InferenceSession(graph.SerializeToString())
    limit = 1 << (params.DATA_PSUM_BITWIDTH - 1)
    stats = {n: {"max_abs_psum": 0, "outside": 0, "outputs": 0, "images_outside": 0, "zeros": 0, "inputs": 0}
             for n in range(len(lps))}
    correct = {"float": 0, "onnxruntime_int8": 0, "hardware_exact_psum": 0, "hardware_wrapped_psum": 0}
    agree = {"hardware_vs_onnxruntime": 0, "wrapped_vs_exact": 0}
    start = time.time()
    for b in range(0, count, BATCH):
        x, y = images[b:b + BATCH], labels[b:b + BATCH]
        with torch.no_grad():
            f = net(torch.from_numpy(x)).numpy().argmax(1)
        q = session.run(None, {"input": x})[0].argmax(1)
        x0 = o2m.quantize_input(model, x)
        out_e, layers = exact.run(x0)
        out_w, _ = wrapped.run(x0)
        h, hw_ = out_e.argmax(1), out_w.argmax(1)
        correct["float"] += int((f == y).sum())
        correct["onnxruntime_int8"] += int((q == y).sum())
        correct["hardware_exact_psum"] += int((h == y).sum())
        correct["hardware_wrapped_psum"] += int((hw_ == y).sum())
        agree["hardware_vs_onnxruntime"] += int((h == q).sum())
        agree["wrapped_vs_exact"] += int((h == hw_).sum())
        for n, (inp, psum, _) in enumerate(layers):
            s = stats[n]
            s["zeros"] += int((inp == 0).sum())
            s["inputs"] += int(inp.size)
            if str(lps[n].layer_name) == "Pooling":
                continue
            a = np.abs(psum)
            s["max_abs_psum"] = max(s["max_abs_psum"], int(a.max()))
            out = (psum >= limit) | (psum < -limit)
            s["outside"] += int(out.sum())
            s["outputs"] += int(psum.size)
            s["images_outside"] += int(out.reshape(len(x), -1).any(1).sum())
        print(f"  {b + len(x)} images: " + ", ".join(f"{k} {100.0 * v / (b + len(x)):.2f} %" for k, v in
                                                    correct.items()) + f" ({time.time() - start:.0f} s)", flush=True)
    result = {"checkpoint": os.path.basename(checkpoint), "arch": ckpt.get("arch"), "images": count,
              "accuracy": {k: 100.0 * v / count for k, v in correct.items()},
              "agreement": {k: 100.0 * v / count for k, v in agree.items()},
              "psum_bits": params.DATA_PSUM_BITWIDTH, "layers": [],
              "prune": ckpt.get("prune", 0.0), "act_sparsity_target": ckpt.get("act_sparsity", 0.0),
              "float_accuracy_checkpoint": ckpt.get("test_accuracy"), "round_relu": args.round_relu}
    # Sparsity as the hardware sees it: zeros of the int8 weights of every Conv / Dense layer (the model's, without
    # the padding channel), and zeros of the inputs of the compute layers after layer 0 (its input is the image and
    # the padding channel), each layer weighted by its multiply-accumulates
    w_zero = w_all = 0
    macs = {}
    for n, p in enumerate(lps):
        kind = str(p.layer_name)
        if kind == "Pooling":
            continue
        w = np.asarray(model[n].weights[0])
        if kind == "Convolution2D" and getattr(model[n], "pad_channels", 0):
            w = w[:, :, :w.shape[2] - model[n].pad_channels, :]          # [row][column][channel][filter]
        w_zero += int((w == 0).sum())
        w_all += int(w.size)
        macs[n] = int(np.asarray(exact.W[n]).size) * (lps[n].iact_size_x * lps[n].iact_size_y if kind != "Dense" else 1)
    zero = {n: stats[n]["zeros"] / stats[n]["inputs"] for n in macs}
    after0 = [n for n in macs if n > 0]
    result["weight_zero_fraction"] = w_zero / w_all
    result["act_zero_fraction_mac"] = sum(zero[n] * macs[n] for n in after0) / sum(macs[n] for n in after0)
    result["act_zero_fraction_mean"] = sum(zero[n] for n in after0) / len(after0)
    print(f"weights 0: {100 * result['weight_zero_fraction']:.2f} %, inputs 0 after layer 0 (MAC-weighted): "
          f"{100 * result['act_zero_fraction_mac']:.2f} % (mean over layers {100 * result['act_zero_fraction_mean']:.2f} %)")
    print(f"\naccuracy on {count} test images: " + ", ".join(f"{k} {v:.2f} %" for k, v in result["accuracy"].items()))
    print("same class: " + ", ".join(f"{k} {v:.2f} %" for k, v in result["agreement"].items()))
    print(f"\n{'layer':>5} {'type':<14} {'input zeros':>11} {'max |psum|':>10} {'/ 2^19':>7} {'outputs > 20 bit':>17} "
          f"{'images':>7}")
    for n, p in enumerate(lps):
        s = stats[n]
        row = {"layer": n, "type": str(p.layer_name), "input_zero_fraction": s["zeros"] / s["inputs"]}
        line = f"{n:>5} {str(p.layer_name):<14} {100.0 * row['input_zero_fraction']:>10.1f} %"
        if s["outputs"]:
            row.update(max_abs_psum=s["max_abs_psum"], outside_fraction=s["outside"] / s["outputs"],
                       images_outside=s["images_outside"], quantize=list(p.quantize[0]), act_min=p.act_min)
            line += (f" {s['max_abs_psum']:>10} {s['max_abs_psum'] / limit:>7.2f} {100.0 * row['outside_fraction']:>16.4f} %"
                     f" {s['images_outside']:>7}")
        result["layers"].append(row)
        print(line)
    path = args.json or os.path.join(HERE, f"eval_{os.path.splitext(os.path.basename(checkpoint))[0]}_{count}.json")
    with open(path, "w") as f:
        json.dump(result, f, indent=1)


if __name__ == "__main__":
    main()
