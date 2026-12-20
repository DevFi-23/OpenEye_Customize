# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""The column-bounded masks of models/nm0_mask.py (N:M0, plan doc/experiments/2026-12-17_nm0_proposal/plan.md, step
P0.2): the column layout is the geometry of tools/nm0_geometry.py (checked against the mapper by test_nm0_groups.py);
a projected layer meets the rule (violations 0) and every column fits W words in the real CSC encoder
(open_eye.conv_wght_encoding.column_entries), exactly W when the kept weights are non-zero; the last position is always
kept and the others are the highest scores; the score is the folded weight; and on the trained VGG16-narrow the masks
equal the prototype of doc/experiments/2026-12-17_nm0_proposal/analysis.py (its columns / rule_mask, taken from the
source without running the script) with the |w| shares and violation rates of analysis.json. The control of step P0.4
(channel_project: 2:4 along the input channels) keeps the highest of every channel group. The checkpoint tests skip
when the checkpoints (gitignored) are not there. Python only, no RTL, no TensorFlow.
"""
import ast
import json
import math
import os
import sys

import numpy as np
import pytest

torch = pytest.importorskip("torch")

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir)
sys.path.insert(0, os.path.join(REPO, "models"))
sys.path.insert(0, os.path.join(REPO, "tools"))
import nm0_geometry as geo  # noqa: E402
import nm0_mask as nm  # noqa: E402
from cifar_vgg import CifarVGG, fold_batchnorm  # noqa: E402
from open_eye.conv_wght_encoding import column_entries  # noqa: E402

PROPOSAL = os.path.join(REPO, "doc", "experiments", "2026-12-17_nm0_proposal")
GEOMETRY = os.path.join(REPO, "doc", "experiments", "2026-12-19_nm0_p0", "geometry_base.json")
BASE = os.path.join(REPO, "doc", "demo_notebooks", "cifar10_vgg16_narrow_model.pth")
SWEEP = os.path.join(REPO, "doc", "demo_notebooks", "vgg16_narrow_sparsity")
M0 = 16
CASES = [(K, b) for K in (1, 2, 4) for b in (8, 4)]          # 50 % (W = 4) and 25 % (W = 2)


def words(column):
    return math.ceil(len(column_entries([int(v) for v in column])) / 2)


def random_weights(K, seed, passes=2, channels=8):
    return np.random.default_rng(seed).standard_normal((passes * M0 * K, channels, 3, 3))


def nonzero_int8(shape, seed):
    rng = np.random.default_rng(seed)
    v = rng.integers(1, 128, size=shape)
    return np.where(rng.random(shape) < 0.5, -v, v)


# ---------------------------------------------------------------- layout, budget, refusals
@pytest.mark.parametrize("K", [1, 2, 4])
@pytest.mark.parametrize("m0", [16, 8])
def test_columns_follow_the_geometry(K, m0):
    F, C = 3 * m0 * K, 2
    w = np.broadcast_to(np.arange(F)[:, None, None, None], (F, C, 3, 2)).copy()   # value = filter
    w = w * 1000 + np.arange(C * 6).reshape(1, C, 3, 2)                            # + position (c, ky, kx)
    cols = nm.columns(w, K, m0)
    assert cols.shape == (F // m0, C, 3, 2, m0)
    for g in range(F // m0):
        want = geo.column_filters(g // K, g % K, K, m0)
        assert (cols[g] // 1000 == np.asarray(want)).all()                        # filters of the formula, in order
        assert (cols[g] % 1000 == np.arange(C * 6).reshape(C, 3, 2)[..., None]).all()   # one position per column
    assert (nm.uncolumns(cols, K, m0) == w).all()
    t = torch.from_numpy(w)
    assert torch.equal(nm.columns(t, K, m0), torch.from_numpy(cols))
    assert torch.equal(nm.uncolumns(nm.columns(t, K, m0), K, m0), t)


def test_budget():
    assert nm.budget(0.5, 16) == 8 and nm.budget(0.25, 16) == 4
    assert nm.budget(0.5, 8) == 4 and nm.budget(0.25, 8) == 2 and nm.budget(0.125, 16) == 2
    for density, m0 in [(0.3, 16), (1 / 16, 16), (1.5, 16), (0.0, 16), (0.5, 32)]:
        with pytest.raises(ValueError):
            nm.budget(density, m0)


def test_refusals():
    with pytest.raises(ValueError, match="whole passes"):
        nm.columns(np.zeros((24, 1, 3, 3)), 1, 16)
    with pytest.raises(ValueError, match="whole passes"):
        nm.project(np.ones((48, 1, 3, 3)), 2, 16, 8)
    s = np.ones((32, 1, 3, 3))
    for budget, sub in [(0, None), (17, None), (5, 4), (2, 5)]:
        with pytest.raises(ValueError):
            nm.project(s, 1, 16, budget, sub)


def test_column_cost_of_the_report_examples():
    """The four example columns of the report (analysis.json "examples", budget 8 = 4 words): the rule's cost counts a
    zero in the last position, and it says over / within 4 words as the real encoder does."""
    with open(os.path.join(PROPOSAL, "analysis.json")) as f:
        examples = json.load(f)["examples"]
    for name, ex in examples.items():
        col = np.asarray(ex["column"])
        w = col[:, None, None, None]                                   # one column: F = 16, C = kh = kw = 1
        assert nm.column_cost(w, 1, M0).item() == ex["cost"] == np.count_nonzero(col) + (col[-1] == 0), name
        assert words(col) == ex["words"]
        assert (nm.violations(w, 1, M0, 8) == 1.0) == (words(col) > 4), name
    assert examples["a"]["cost"] == 9 and examples["c"]["cost"] == 8          # a: 8 values + its zero at the end


# ---------------------------------------------------------------- 1. the projection meets the rule
@pytest.mark.parametrize("K,budget", CASES)
def test_projection_meets_the_rule(K, budget):
    w = random_weights(K, seed=K * 10 + budget)
    assert nm.violations(w, K, M0, budget) == 1.0                      # dense: every column over the budget
    mask = nm.project(np.abs(w), K, M0, budget)
    assert mask.dtype == bool and mask.shape == w.shape
    assert nm.violations(w * mask, K, M0, budget) == 0.0
    assert mask.mean() == budget / M0                                  # the density
    t = torch.from_numpy(np.abs(w))
    tmask = nm.project(t, K, M0, budget)                               # torch in, torch.bool out, same mask
    assert tmask.dtype == torch.bool and torch.equal(tmask, torch.from_numpy(mask))
    assert nm.violations(torch.from_numpy(w) * tmask, K, M0, budget) == 0.0


# ---------------------------------------------------------------- 2. the real encoder: W words per column
@pytest.mark.parametrize("K,budget", CASES)
def test_projected_columns_fit_w_words_in_the_encoder(K, budget):
    W = budget // 2
    q = nonzero_int8((2 * M0 * K, 8, 3, 3), seed=K + budget)
    mask = nm.project(np.abs(q).astype(float) + np.random.default_rng(K).random(q.shape), K, M0, budget)
    kept = q * mask
    cols = nm.columns(kept, K, M0).reshape(-1, M0)
    assert all(words(c) == W for c in cols)                            # non-zero kept weights: exactly W words
    # kept weights that are 0 after all (quantization can round one to 0, the last position included): still <= W
    rng = np.random.default_rng(budget)
    zeroed = kept * (rng.random(kept.shape) >= 0.3)
    zeroed_cols = nm.columns(zeroed, K, M0).reshape(-1, M0)
    assert nm.violations(zeroed, K, M0, budget) == 0.0
    assert all(words(c) <= W for c in zeroed_cols)
    assert any(c[-1] == 0 for c in zeroed_cols) and any(words(c) == W for c in zeroed_cols)
    # one weight more than the projection keeps breaks the encoder's W words
    over = nm.columns(q * mask, K, M0).reshape(-1, M0)[0].copy()
    over[np.flatnonzero(over == 0)[0]] = 5
    assert words(over) > W


# ---------------------------------------------------------------- 3. last position kept, the others the highest scores
@pytest.mark.parametrize("K", [1, 2, 4])
@pytest.mark.parametrize("sub,budget", [(16, 8), (16, 4), (16, 1), (8, 4), (8, 2), (4, 2), (4, 1)])
def test_keeps_the_last_position_and_the_highest_scores(K, sub, budget):
    score = np.random.default_rng(sub * 7 + budget).random((2 * M0 * K, 4, 3, 3)) + 0.01   # distinct, > 0
    mask = nm.project(score, K, M0, budget, sub)
    s_blocks = nm.columns(score, K, M0).reshape(-1, sub)
    m_blocks = nm.columns(mask, K, M0).reshape(-1, sub)
    assert m_blocks[:, -1].all()                                       # last position of every block
    assert (m_blocks.sum(-1) == budget).all()
    for s, m in zip(s_blocks, m_blocks):                               # brute force: the budget - 1 best of the others
        best = set(np.argsort(-s[:-1])[:budget - 1].tolist())
        assert set(np.flatnonzero(m[:-1]).tolist()) == best
    if sub == M0:
        assert nm.violations(np.where(mask, 1.0, 0.0), K, M0, budget) == 0.0
    else:                                                              # nested: the whole column meets the total
        total = budget * (M0 // sub)
        assert nm.violations(np.where(mask, 1.0, 0.0), K, M0, total) == 0.0


def test_ties_keep_the_lower_positions():
    mask = nm.project(np.ones((16, 1, 1, 1)), 1, M0, 4)[:, 0, 0, 0]
    assert mask.tolist() == [True] * 3 + [False] * 12 + [True]


# ---------------------------------------------------------------- control of P0.4: 2:4 along the input channels
@pytest.mark.parametrize("keep,group", [(2, 4), (1, 4), (4, 8), (1, 2)])
def test_channel_project_keeps_the_highest_of_every_channel_group(keep, group):
    score = np.abs(np.random.default_rng(keep * 10 + group).standard_normal((6, 16, 3, 3)))
    mask = nm.channel_project(score, keep, group)
    assert mask.shape == score.shape and mask.dtype == bool
    for f in range(6):
        for c0 in range(0, 16, group):
            for y in range(3):
                for x in range(3):
                    s = score[f, c0:c0 + group, y, x]
                    expect = np.zeros(group, dtype=bool)
                    expect[np.argsort(-s, kind="stable")[:keep]] = True
                    assert mask[f, c0:c0 + group, y, x].tolist() == expect.tolist()
    assert nm.channel_violations(score * mask, keep, group) == 0.0
    assert nm.channel_violations(score, keep, group) == (1.0 if keep < group else 0.0)
    t = nm.channel_project(torch.from_numpy(score), keep, group)
    assert t.dtype == torch.bool and np.array_equal(t.numpy(), mask)


def test_channel_project_ties_and_refusals():
    mask = nm.channel_project(np.ones((1, 8, 1, 1)), 2, 4)[0, :, 0, 0]
    assert mask.tolist() == [True, True, False, False] * 2
    with pytest.raises(ValueError, match="divide"):
        nm.channel_project(np.ones((1, 6, 1, 1)), 2, 4)
    with pytest.raises(ValueError, match="keep"):
        nm.channel_project(np.ones((1, 8, 1, 1)), 5, 4)
    with pytest.raises(ValueError, match="divide"):
        nm.channel_violations(np.ones((1, 3, 3, 3)), 2, 4)      # conv 0: 3 input channels
    w = np.zeros((1, 8, 1, 1))
    w[0, :3] = 1                                      # 3 of the first 4 channels: one group of 2 over keep 2
    assert nm.channel_violations(w, 2, 4) == 0.5


# ---------------------------------------------------------------- the score: folded weights (D6)
def test_folded_score_is_the_folded_weight():
    torch.manual_seed(1)
    model = CifarVGG("vgg16_narrow", batch_norm=True)
    with torch.no_grad():
        for m in model.features:
            if isinstance(m, torch.nn.BatchNorm2d):
                m.running_var.uniform_(0.2, 3.0)
                m.weight.uniform_(-1.5, 1.5)                           # negative gamma too: the score is |.|
    model.eval()
    folded = [m for m in fold_batchnorm(model).features if isinstance(m, torch.nn.Conv2d)]
    pairs = nm.conv_bn_pairs(model)
    assert len(pairs) == 13 and all(bn is not None for _, bn in pairs)
    for (conv, bn), f in zip(pairs, folded):
        score = nm.folded_score(conv, bn)
        assert not score.requires_grad and torch.equal(score, f.weight.detach().abs())
    plain = CifarVGG("vgg16_narrow", batch_norm=False)
    conv, bn = nm.conv_bn_pairs(plain)[3]
    assert bn is None and torch.equal(nm.folded_score(conv), conv.weight.detach().abs())


# ---------------------------------------------------------------- 4. the trained VGG16-narrow against the prototype
def prototype():
    """columns and rule_mask of analysis.py, from its source (importing the script would chdir and load TensorFlow)."""
    path = os.path.join(PROPOSAL, "analysis.py")
    with open(path) as f:
        tree = ast.parse(f.read())
    body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("columns", "rule_mask")]
    assert len(body) == 2
    ns = {"np": np}
    exec(compile(ast.Module(body=body, type_ignores=[]), path, "exec"), ns)
    return ns


def conv_weights(path):
    sd = torch.load(path, map_location="cpu", weights_only=False)["model_state_dict"]
    return [v.numpy() for v in sd.values() if v.dim() == 4]


def geometry_k():
    with open(GEOMETRY) as f:
        convs = json.load(f)["convs"]
    assert all(c["M0"] == M0 for c in convs)
    return [c["K"] for c in convs]


def analysis_json():
    with open(os.path.join(PROPOSAL, "analysis.json")) as f:
        return json.load(f)


@pytest.mark.skipif(not os.path.exists(BASE), reason="trained VGG16-narrow checkpoint not available (gitignored)")
def test_base_checkpoint_equals_the_prototype():
    proto, ks, ws = prototype(), geometry_k(), conv_weights(BASE)
    expected = {row["density"]: row for row in analysis_json()["l1_kept"]}
    for density in (0.5, 0.25):
        for sub in (16, 8, 4):
            budget = int(sub * density)
            shares = []
            for w, K in list(zip(ws, ks))[1:]:                         # conv 1-12 (conv 0 stays dense, D3)
                mask = nm.project(np.abs(w), K, M0, budget, sub)
                assert (mask == proto["rule_mask"](w, K, M0, budget, sub)).all()
                if sub == M0:
                    assert nm.violations(w * mask, K, M0, budget) == 0.0
                shares.append(float(np.abs(w)[mask].sum() / np.abs(w).sum()))
            assert np.mean(shares) == pytest.approx(expected[density][f"block{sub}"], rel=1e-9)
    # the shares of the plan (appendix A): 77.5 % at 50 %, 47.2 % at 25 %
    assert round(100 * expected[0.5]["block16"], 1) == 77.5 and round(100 * expected[0.25]["block16"], 1) == 47.2


@pytest.mark.skipif(not os.path.exists(BASE), reason="trained VGG16-narrow checkpoint not available (gitignored)")
def test_base_checkpoint_score_is_its_folded_weight():
    ckpt = torch.load(BASE, map_location="cpu", weights_only=False)
    model = CifarVGG(ckpt["arch"], batch_norm=True)
    model.load_state_dict(ckpt["bn_state_dict"])
    model.eval()
    folded = [torch.from_numpy(w) for w in conv_weights(BASE)]
    for (conv, bn), f in zip(nm.conv_bn_pairs(model), folded):
        assert torch.equal(nm.folded_score(conv, bn), f.abs())


@pytest.mark.skipif(not all(os.path.exists(os.path.join(SWEEP, n + ".pth")) for n in ("w50_ft", "w70_ft", "w80_ft")),
                    reason="unstructured sweep checkpoints not available (gitignored)")
def test_violations_of_the_unstructured_checkpoints():
    ks = geometry_k()
    for row in analysis_json()["violations"]:
        path = os.path.join(SWEEP, row["checkpoint"] + ".pth")
        if not os.path.exists(path):
            continue
        pairs = list(zip(conv_weights(path), ks))[1:]
        assert np.mean([nm.violations(w, K, M0, 8) for w, K in pairs]) == pytest.approx(row["rule50"], rel=1e-9)
        assert np.mean([nm.violations(w, K, M0, 4) for w, K in pairs]) == pytest.approx(row["rule25"], rel=1e-9)
