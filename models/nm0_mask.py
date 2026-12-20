# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Column-bounded weight masks for OpenEye's CSC weights (N:M0; plan doc/experiments/2026-12-17_nm0_proposal/plan.md,
step P0.2; report doc/reports/2026-12-17_DeXuat_NM0, sections 6.1-6.3). torch + numpy only (no TensorFlow / onnx), so
models/train_cifar.py can use it while training.

Geometry (tools/nm0_geometry.py, checked against the weight mapper by test/test_nm0_groups.py): a weight column of a PE
holds the M0 filters f = p * M0 * K + j * K + o (j = 0 ... M0 - 1) of one group (p, o) at one position (c, ky, kx);
K = different_kernels_per_calculation and M0 = used_psum_per_PE of the layer on the target build. columns() lays a conv
weight [F, C, kh, kw] out as [groups, C, kh, kw, M0], group g = p * K + o.

The rule: the CSC encoder (open_eye.conv_wght_encoding.column_entries, two 12-bit entries per 24-bit word) fits a
column in W words iff
    nonzeros + (1 if the last position j = M0 - 1 is 0) <= 2W           (M0 <= 16)
(checked exhaustively for M0 16 / 8 / 4, analysis.json "rule"). budget(density, M0) = 2W = density * M0: 8 for 50 %,
4 for 25 % at M0 = 16. project() keeps, in every column, the last position and the budget - 1 highest-scoring of the
others: dropping the last position would not save an entry (its zero costs the end-of-column entry), keeping it adds
a real weight. With sub < M0 (nested masks, report section 6.5) every block of `sub` positions keeps its own last
position and budget - 1 others; the whole column then holds budget * M0 / sub weights with its last one kept, so it
meets the rule for that total.

The score is |weight after folding the batch normalization| (folded_score, decision D6 of the plan): a column mixes
filters with different BN factors, and the folded weights are what the hardware holds (and what analysis.py used).

Functions take numpy arrays or torch tensors; project() returns a mask of the same kind (torch.bool on the score's
device for a tensor).
"""
import numpy as np

try:
    import torch
except ImportError:                                  # numpy-only use (analysis scripts)
    torch = None

RULE_M0_MAX = 16                                     # 4-bit overhead: at most 15 zeros before an entry


def _is_torch(x):
    return torch is not None and isinstance(x, torch.Tensor)


def _numpy(x):
    return x.detach().cpu().numpy() if _is_torch(x) else np.asarray(x)


def _check_geometry(F, K, M0):
    if K < 1 or M0 < 1:
        raise ValueError(f"K = {K}, M0 = {M0}: both must be at least 1")
    if F % (M0 * K):
        raise ValueError(f"{F} filters are not whole passes of M0 * K = {M0} * {K} filters (the toolchain's "
                         f"check_full_passes refuses such a layer, bug #40)")


def budget(density, M0):
    """2W, the entries a column may use: density * M0, an even integer from 2 to M0 (W = density * M0 / 2 words)."""
    two_w = density * M0
    if abs(two_w - round(two_w)) > 1e-9 or round(two_w) % 2 or not 2 <= round(two_w) <= M0:
        raise ValueError(f"density {density} at M0 = {M0}: density * M0 = {two_w} is not an even integer in [2, {M0}]")
    if M0 > RULE_M0_MAX:
        raise ValueError(f"M0 = {M0}: the column rule holds for M0 <= {RULE_M0_MAX} (runs of at most 15 zeros)")
    return int(round(two_w))


def columns(w, K, M0):
    """[F, C, kh, kw] -> [groups, C, kh, kw, M0]: filter f = p * M0 * K + j * K + o at position j of group p * K + o.
    A copy for numpy (np.moveaxis + reshape), the same for torch (movedim + reshape)."""
    F = w.shape[0]
    _check_geometry(F, K, M0)
    a = w.reshape(F // (M0 * K), M0, K, *w.shape[1:])
    a = torch.movedim(a, 1, -1) if _is_torch(a) else np.moveaxis(a, 1, -1)
    return a.reshape(-1, *w.shape[1:], M0)


def uncolumns(c, K, M0):
    """The inverse of columns: [groups, C, kh, kw, M0] -> [F, C, kh, kw]."""
    groups, rest = c.shape[0], tuple(c.shape[1:-1])
    if groups % K:
        raise ValueError(f"{groups} groups are not whole passes of K = {K} groups")
    a = c.reshape(groups // K, K, *rest, M0)
    a = torch.movedim(a, -1, 1) if _is_torch(a) else np.moveaxis(a, -1, 1)
    return a.reshape(groups * M0, *rest)


def project(score, K, M0, budget, sub=None):
    """Mask (True = kept) of the shape of score [F, C, kh, kw]: in every block of `sub` positions of a column (default
    sub = M0, the whole column) the last position and the budget - 1 highest scores among the others (ties: the lower
    position). Magnitude-optimal for the rule: no mask that meets it keeps more score."""
    s = _numpy(score)
    sub = M0 if sub is None else sub
    if sub < 1 or M0 % sub:
        raise ValueError(f"block of {sub} positions does not divide the column of M0 = {M0}")
    if not 1 <= budget <= sub:
        raise ValueError(f"budget {budget} for blocks of {sub} positions: use 1 ... {sub}")
    cols = columns(s, K, M0)
    blocks = cols.reshape(-1, sub)
    keep = np.zeros(blocks.shape, dtype=bool)
    keep[:, -1] = True
    if budget >= 2:
        order = np.argsort(-blocks[:, :-1], axis=-1, kind="stable")[:, :budget - 1]
        np.put_along_axis(keep[:, :-1], order, True, axis=-1)
    mask = uncolumns(keep.reshape(cols.shape), K, M0)
    if _is_torch(score):
        return torch.from_numpy(mask).to(score.device)
    return mask


def column_cost(w, K, M0):
    """Entries the rule counts per column: nonzeros + (1 if the last position is 0); [groups, C, kh, kw]."""
    nz = _numpy(columns(w, K, M0)) != 0
    return nz.sum(-1) + ~nz[..., -1]


def violations(w, K, M0, budget):
    """Fraction of the columns of w [F, C, kh, kw] over the budget (whole columns of M0 positions)."""
    return float((column_cost(w, K, M0) > budget).mean())


def channel_project(score, keep, group=4):
    """Control, not the hardware rule (plan P0.4 c24_ft; NVIDIA's 2:4 along the input channels, report section 3.7):
    mask (True = kept) of the shape of score [F, C, kh, kw] keeping the `keep` highest scores of every `group`
    consecutive input channels at each (filter, ky, kx) (ties: the lower channel)."""
    s = _numpy(score)
    F, C = s.shape[:2]
    if group < 1 or C % group:
        raise ValueError(f"groups of {group} channels do not divide C = {C}")
    if not 1 <= keep <= group:
        raise ValueError(f"keep {keep} of groups of {group} channels: use 1 ... {group}")
    g = np.moveaxis(s.reshape(F, C // group, group, *s.shape[2:]), 2, -1)          # [F, C/g, kh, kw, group]
    mask = np.zeros(g.shape, dtype=bool)
    order = np.argsort(-g, axis=-1, kind="stable")[..., :keep]
    np.put_along_axis(mask, order, True, axis=-1)
    mask = np.moveaxis(mask, -1, 2).reshape(s.shape)
    if _is_torch(score):
        return torch.from_numpy(mask).to(score.device)
    return mask


def channel_violations(w, keep, group=4):
    """Fraction of the groups of `group` consecutive input channels (at each filter, ky, kx) with more than `keep`
    nonzeros."""
    a = _numpy(w)
    F, C = a.shape[:2]
    if group < 1 or C % group:
        raise ValueError(f"groups of {group} channels do not divide C = {C}")
    nz = (a.reshape(F, C // group, group, *a.shape[2:]) != 0).sum(2)
    return float((nz > keep).mean())


def folded_score(conv, bn=None):
    """|w * gamma / sqrt(var + eps)| of a Conv2d followed by a BatchNorm2d (eval statistics), computed as
    cifar_vgg.fold_batchnorm folds it, so equal to |folded weight|; |w| without bn. No gradient."""
    with torch.no_grad():
        w = conv.weight
        if bn is not None:
            factor = bn.weight / torch.sqrt(bn.running_var + bn.eps)
            w = w * factor[:, None, None, None]
        return w.abs().detach().clone()


def conv_bn_pairs(model):
    """(Conv2d, the BatchNorm2d right after it or None) of a cifar_vgg.CifarVGG, in conv order (conv 0 ...)."""
    layers = list(model.features)
    return [(m, layers[i + 1] if i + 1 < len(layers) and isinstance(layers[i + 1], torch.nn.BatchNorm2d) else None)
            for i, m in enumerate(layers) if isinstance(m, torch.nn.Conv2d)]
