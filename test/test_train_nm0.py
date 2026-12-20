# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""--nm0 of models/train_cifar.py (N:M0 column-bounded weights, plan doc/experiments/2026-12-17_nm0_proposal/plan.md,
step P0.3): the geometry JSON checked against the model; the fixed mask stays through optimizer steps; SR-STE computes
the forward with w * M, passes the gradient straight through to every weight (equal to the gradient of the masked
network), adds lambda (1 - M) w before the step, recomputes M after it, and fix() ends it with masked weights and the
convs' own forward; and main() end to end (one-shot, fixed fine-tune, SR-STE + fixed epochs, --resume, refusals) on a
few random images in place of CIFAR-10: 0 columns over the budget in the saved folded weights, the masks of the --init
network, the "nm0" entry, the state dict keys of a --prune checkpoint, readable by trained_models.load_trained; and the
controls of step P0.4 (--nm0-sub blocks within the column, --nm0-group channel). CPU, Python only, no dataset.
"""
import json
import os
import sys

import numpy as np
import pytest

torch = pytest.importorskip("torch")

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir)
sys.path.insert(0, os.path.join(REPO, "models"))
import nm0_mask as nm  # noqa: E402
import train_cifar as tc  # noqa: E402
from cifar_vgg import CifarVGG, fold_batchnorm  # noqa: E402
from trained_models import load_trained  # noqa: E402

GEOMETRY = os.path.join(REPO, "doc", "experiments", "2026-12-19_nm0_p0", "geometry_base.json")
LAYERS = list(range(1, 13))


def trained_like(seed):
    """VGG16-narrow with batch normalization statistics / affine parameters that are not the identity, eval mode."""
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


def geometry():
    with open(GEOMETRY) as f:
        return json.load(f)


def folded_violations(model_or_folded, budget, layers=LAYERS, folded=False):
    f = model_or_folded if folded else fold_batchnorm(model_or_folded)
    convs = [m for m in f.features if isinstance(m, torch.nn.Conv2d)]
    g = geometry()["convs"]
    return [nm.violations(convs[i].weight.detach(), g[i]["K"], g[i]["M0"], budget) for i in layers]


def batch(seed, n=4):
    gen = torch.Generator().manual_seed(seed)
    return torch.randn(n, 3, 32, 32, generator=gen), torch.randint(0, 10, (n,), generator=gen)


def sgd(model, lr=0.05):
    opt = torch.optim.SGD(model.parameters(), lr=lr, momentum=0.9, nesterov=True, weight_decay=5e-4)
    return opt, torch.optim.lr_scheduler.LambdaLR(opt, lambda step: 1.0)


# ---------------------------------------------------------------- arguments and geometry
def test_parse_layers():
    assert tc.parse_layers("1-12", 13) == LAYERS
    assert tc.parse_layers("0,3,5-7", 13) == [0, 3, 5, 6, 7]
    assert tc.parse_layers("4", 13) == [4]
    for bad in ("1-13", "-1", "a-b", "", "3-2"):
        with pytest.raises(ValueError):
            tc.parse_layers(bad, 13)


def test_geometry_is_checked_against_the_model(tmp_path):
    model = trained_like(1)
    assert tc.read_nm0_geometry(GEOMETRY, model)["convs"][7]["K"] == 4
    g = geometry()
    g["convs"][5]["filters"] = 32
    (tmp_path / "filters.json").write_text(json.dumps(g))
    with pytest.raises(ValueError, match="conv 5"):
        tc.read_nm0_geometry(str(tmp_path / "filters.json"), model)
    g = geometry()
    g["convs"] = g["convs"][:12]
    (tmp_path / "count.json").write_text(json.dumps(g))
    with pytest.raises(ValueError, match="12 convs"):
        tc.read_nm0_geometry(str(tmp_path / "count.json"), model)


# ---------------------------------------------------------------- fixed mask
@pytest.mark.parametrize("density,budget", [(0.5, 8), (0.25, 4)])
def test_fixed_mask_stays_through_steps(density, budget):
    model = trained_like(2)
    init = [m.weight.detach().clone() for m in tc.weighted_layers(model)]
    nm0 = tc.NM0(model, geometry(), LAYERS, density)
    assert nm0.mode == "fixed" and nm0.budgets == [budget] * 12
    masks = [m.clone() for m in nm0.masks]
    convs = [c for c, _ in nm.conv_bn_pairs(model)]
    for i, mask in zip(LAYERS, masks):
        assert float(mask.float().mean()) == budget / 16
        assert torch.equal(convs[i].weight == 0, ~mask)               # the mask of the --init network, applied
    assert folded_violations(model, budget) == [0.0] * 12
    model.train()
    opt, sched = sgd(model)
    for step in range(2):
        x, y = batch(step)
        tc.train_step(model, x, y, torch.nn.CrossEntropyLoss(), opt, sched, (), nm0)
    for i, mask in zip(LAYERS, masks):
        w = convs[i].weight
        assert not w[~mask].any() and w[mask].all()                    # pruned stay 0, kept are not 0
        assert not torch.equal(w[mask], init[i][mask])                 # and they trained
    assert all(torch.equal(a, b) for a, b in zip(nm0.masks, masks))
    assert folded_violations(model, budget) == [0.0] * 12
    assert bool(convs[0].weight.all())                                 # conv 0 stays dense (D3)


# ---------------------------------------------------------------- SR-STE
def test_srste_forward_gradient_decay_and_fix():
    decay = 1e-2
    model = trained_like(3)
    keys = set(model.state_dict())
    nm0 = tc.NM0(model, geometry(), LAYERS, 0.25, "srste", decay)
    convs = [c for c, _ in nm.conv_bn_pairs(model)]
    assert nm0.mode == "ste" and all(bool(convs[i].weight.all()) for i in LAYERS)    # weights stay dense
    assert set(model.state_dict()) == keys                             # no mask buffer, no wrapper in the state dict

    # the forward is the masked network's, the gradient of w is the masked network's gradient (straight through)
    masked = trained_like(3)
    with torch.no_grad():
        for i, mask in zip(LAYERS, nm0.masks):
            [c for c, _ in nm.conv_bn_pairs(masked)][i].weight.mul_(mask)
    x, y = batch(10)
    for net in (model, masked):
        net.zero_grad()
        torch.nn.functional.cross_entropy(net(x), y).backward()
    with torch.no_grad():
        assert torch.allclose(model(x), masked(x), atol=1e-5)
    masked_convs = [c for c, _ in nm.conv_bn_pairs(masked)]
    for i, mask in zip(LAYERS, nm0.masks):
        g = convs[i].weight.grad
        assert torch.allclose(g, masked_convs[i].weight.grad, atol=1e-6)
        assert g[~mask].abs().sum() > 0                                # pruned weights get a gradient

    # decay: lambda (1 - M) w added to the gradient of the pruned weights only
    before = [convs[i].weight.grad.clone() for i in LAYERS]
    nm0.before_step()
    for i, mask, g0 in zip(LAYERS, nm0.masks, before):
        w = convs[i].weight.detach()
        assert torch.allclose(convs[i].weight.grad - g0, decay * (~mask) * w, atol=1e-7)

    # after a step the mask is recomputed from the current weights
    model.train()
    opt, sched = sgd(model, lr=0.1)
    for step in range(3):
        xb, yb = batch(20 + step)
        tc.train_step(model, xb, yb, torch.nn.CrossEntropyLoss(), opt, sched, (), nm0)
    for (conv, bn), mask, g in zip(nm0.pairs, nm0.masks, nm0.geometry):
        assert torch.equal(mask, nm.project(nm.folded_score(conv, bn), g["K"], g["M0"], 4))
    assert all(bool(convs[i].weight.all()) for i in LAYERS)            # still dense parameters

    # fix: final projection, masked weights, the convs' own forward
    nm0.fix()
    assert nm0.mode == "fixed" and all("forward" not in convs[i].__dict__ for i in LAYERS)
    for i, mask in zip(LAYERS, nm0.masks):
        assert torch.equal(convs[i].weight == 0, ~mask)
    assert folded_violations(model, 4) == [0.0] * 12
    xb, yb = batch(30)
    tc.train_step(model, xb, yb, torch.nn.CrossEntropyLoss(), opt, sched, (), nm0)
    assert folded_violations(model, 4) == [0.0] * 12 and set(model.state_dict()) == keys


# ---------------------------------------------------------------- main() end to end, random images for CIFAR-10
@pytest.fixture
def fake_cifar(monkeypatch):
    from open_eye import data_create

    def images(split, indices):
        n = 16 if split == "train" else 8
        rng = np.random.default_rng(0 if split == "train" else 1)
        return rng.standard_normal((n, 3, 32, 32)).astype(np.float32), rng.integers(0, 10, n)
    monkeypatch.setattr(data_create, "cifar10_images", images)


@pytest.fixture
def init(tmp_path):
    model = trained_like(4)
    path = tmp_path / "init.pth"
    torch.save({"arch": "vgg16_narrow", "dataset": "cifar10", "bn_state_dict": model.state_dict(),
                "model_state_dict": fold_batchnorm(model).state_dict(), "epoch": 1, "test_accuracy": 0.0}, path)
    return str(path), model


def nm0_args(init_path, density, out, *extra):
    return ["--init", init_path, "--nm0", str(density), "--nm0-geometry", GEOMETRY, "--out", str(out), *extra]


def saved(path):
    return torch.load(path, map_location="cpu")


def test_main_one_shot(fake_cifar, init, tmp_path):
    path, model = init
    out = tmp_path / "nm50_os.pth"
    tc.main(nm0_args(path, 0.5, out, "--epochs", "0"))
    ck = saved(out)
    assert ck["nm0"] == {"density": 0.5, "budget": [8] * 12, "method": "fixed", "layers": LAYERS,
                         "srste_decay": None, "final_epochs": 0, "geometry": geometry()}
    net, ck2, dataset = load_trained(str(out))                         # the toolchain reads it as any checkpoint
    assert dataset == "cifar10" and ck2["arch"] == "vgg16_narrow"
    assert folded_violations(net, 8, folded=True) == [0.0] * 12
    # exactly the masks of the --init network (folded scores), nothing else changed
    folded_init = [m.weight.detach() for m in fold_batchnorm(model).features if isinstance(m, torch.nn.Conv2d)]
    convs = [m.weight.detach() for m in net.features if isinstance(m, torch.nn.Conv2d)]
    g = geometry()["convs"]
    for i in range(13):
        if i in LAYERS:
            mask = torch.from_numpy(nm.project(folded_init[i].abs().numpy(), g[i]["K"], g[i]["M0"], 8))
            assert torch.equal(convs[i], folded_init[i] * mask)
        else:
            assert torch.equal(convs[i], folded_init[i])               # conv 0 dense
    assert bool(net.classifier.weight.all())
    # same keys as a --prune checkpoint, plus "nm0"
    prune = tmp_path / "w50_os.pth"
    tc.main(["--init", path, "--prune", "0.5", "--epochs", "0", "--out", str(prune)])
    pk = saved(prune)
    assert set(ck) == set(pk) | {"nm0"}
    assert list(ck["model_state_dict"]) == list(pk["model_state_dict"])
    assert list(ck["bn_state_dict"]) == list(pk["bn_state_dict"])


def test_main_fixed_fine_tune(fake_cifar, init, tmp_path):
    path, model = init
    one_shot, tuned = tmp_path / "os.pth", tmp_path / "ft.pth"
    tc.main(nm0_args(path, 0.25, one_shot, "--epochs", "0"))
    tc.main(nm0_args(path, 0.25, tuned, "--epochs", "1", "--lr", "0.01"))
    a, b = saved(one_shot), saved(tuned)
    assert b["epoch"] == 1 and len(b["history"]) == 1 and b["nm0"]["budget"] == [4] * 12
    for key, wa in a["model_state_dict"].items():
        if key.startswith("features") and key.endswith("weight") and wa.dim() == 4:
            wb = b["model_state_dict"][key]
            assert torch.equal(wa == 0, wb == 0) or key == "features.0.weight"     # same zeros: the fixed mask
    assert not torch.equal(a["model_state_dict"]["features.2.weight"], b["model_state_dict"]["features.2.weight"])
    net, _, _ = load_trained(str(tuned))
    assert folded_violations(net, 4, folded=True) == [0.0] * 12


def test_main_srste_then_fixed_and_resume(fake_cifar, init, tmp_path, capsys):
    path, _ = init
    out = tmp_path / "nm25_sr.pth"
    args = nm0_args(path, 0.25, out, "--nm0-method", "srste", "--epochs", "1", "--nm0-final-epochs", "1",
                    "--lr", "0.01")
    tc.main(args)
    text = capsys.readouterr().out
    assert "SR-STE mask fixed after epoch 1" in text and "0 columns over the budget" in text
    ck = saved(out)
    assert ck["epoch"] == 2 and len(ck["history"]) == 2
    assert ck["nm0"]["method"] == "srste" and ck["nm0"]["srste_decay"] == 2e-4 and ck["nm0"]["final_epochs"] == 1
    net, _, _ = load_trained(str(out))
    assert folded_violations(net, 4, folded=True) == [0.0] * 12
    last = saved(tmp_path / "nm25_sr.last.pth")
    assert last["epoch"] == 2 and last["nm0"]["mode"] == "fixed" and len(last["nm0"]["masks"]) == 12
    # --resume after the last epoch: nothing left to train, the saved masks and weights come back as they were
    tc.main(args + ["--resume"])
    assert "resumed" in capsys.readouterr().out
    again = saved(out)
    for key, w in ck["model_state_dict"].items():
        assert torch.equal(w, again["model_state_dict"][key])


def test_main_srste_epochs_0_only_projects(fake_cifar, init, tmp_path):
    path, _ = init
    a, b = tmp_path / "fixed.pth", tmp_path / "srste.pth"
    tc.main(nm0_args(path, 0.5, a, "--epochs", "0"))
    tc.main(nm0_args(path, 0.5, b, "--epochs", "0", "--nm0-method", "srste"))
    wa, wb = saved(a)["model_state_dict"], saved(b)["model_state_dict"]
    assert all(torch.equal(wa[k], wb[k]) for k in wa)
    assert saved(b)["epoch"] == 0 and saved(b)["nm0"]["final_epochs"] == 0


def test_main_refusals(fake_cifar, init, tmp_path):
    path, _ = init
    out = tmp_path / "x.pth"
    for argv in (nm0_args(path, 0.5, out, "--prune", "0.5"),                         # one or the other
                 ["--init", path, "--nm0", "0.5", "--out", str(out)],                # no geometry
                 ["--nm0", "0.5", "--nm0-geometry", GEOMETRY, "--epochs", "1", "--out", str(out)],   # no --init
                 nm0_args(path, 0.5, out, "--nm0-final-epochs", "-1")):
        with pytest.raises(SystemExit):
            tc.main(argv)
    with pytest.raises(ValueError, match="density"):
        tc.main(nm0_args(path, 0.3, out, "--epochs", "0"))
    with pytest.raises(ValueError, match="nm0-layers"):
        tc.main(nm0_args(path, 0.5, out, "--epochs", "0", "--nm0-layers", "1-13"))
    assert not out.exists()


# ---------------------------------------------------------------- controls of step P0.4
def test_sub_blocks_keep_their_last_position_and_meet_the_column_rule():
    model = trained_like(5)
    nm0 = tc.NM0(model, geometry(), LAYERS, 0.5, sub=4)
    assert (nm0.sub, nm0.block_budget, nm0.budgets) == (4, 2, [8] * 12)
    convs = [c for c, _ in nm.conv_bn_pairs(model)]
    g = geometry()["convs"]
    for i, mask, (conv, bn) in zip(LAYERS, nm0.masks, nm0.pairs):
        assert torch.equal(mask, nm.project(nm.folded_score(conv, bn), g[i]["K"], g[i]["M0"], 2, 4))
        blocks = nm.columns(mask.numpy(), g[i]["K"], g[i]["M0"]).reshape(-1, 4)
        assert blocks[:, -1].all() and (blocks.sum(-1) == 2).all()              # 2 of every 4, the last one kept
        assert torch.equal(convs[i].weight == 0, ~mask)
    assert folded_violations(model, 8) == [0.0] * 12
    for density, sub, text in ((0.5, 3, "integer"), (0.25, 2, "integer"), (0.5, 6, "divide")):
        with pytest.raises(ValueError, match=text):
            tc.NM0(trained_like(5), geometry(), LAYERS, density, sub=sub)


def test_main_controls_sub4_and_channel(fake_cifar, init, tmp_path, capsys):
    path, _ = init
    sub4, c24 = tmp_path / "nm50_sub4.pth", tmp_path / "c24.pth"
    tc.main(nm0_args(path, 0.5, sub4, "--epochs", "1", "--lr", "0.01", "--nm0-sub", "4"))
    ck = saved(sub4)
    assert {k: ck["nm0"][k] for k in ("group", "sub", "block_budget", "budget")} == \
        {"group": "column", "sub": 4, "block_budget": 2, "budget": [8] * 12}
    net, _, _ = load_trained(str(sub4))
    assert folded_violations(net, 8, folded=True) == [0.0] * 12
    capsys.readouterr()
    tc.main(nm0_args(path, 0.5, c24, "--epochs", "1", "--lr", "0.01", "--nm0-group", "channel"))
    assert "0 channel groups over the budget" in capsys.readouterr().out
    ck = saved(c24)
    assert {k: ck["nm0"][k] for k in ("group", "sub", "block_budget")} == {"group": "channel", "sub": 4,
                                                                            "block_budget": 2}
    net, _, _ = load_trained(str(c24))
    convs = [m.weight.detach() for m in net.features if isinstance(m, torch.nn.Conv2d)]
    for i in LAYERS:
        nz = (convs[i].reshape(convs[i].shape[0], -1, 4, *convs[i].shape[2:]) != 0).sum(2)
        assert int(nz.max()) <= 2 and nm.channel_violations(convs[i], 2, 4) == 0.0
    assert max(folded_violations(net, 8, folded=True)) > 0       # a control: not the hardware column rule
    assert bool(convs[0].all())
