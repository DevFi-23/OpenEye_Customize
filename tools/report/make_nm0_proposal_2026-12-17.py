#!/usr/bin/env python3
# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Build the Word proposal (Vietnamese, 2026-12-17) for a new direction: structured weight sparsity bounded per PE
column ("N:M0 along the filters", a density-bound block the size of a PE column), co-designed with the OpenEye
row-stationary CSC datapath. It explains the idea, the algorithms (grouping from the mapper, projection, training,
filter relabelling, nested masks, block length) and the hardware consequences, with block diagrams.

Inputs (measured):
  doc/experiments/2026-12-17_nm0_proposal/analysis.json      encoder and rule checks, masks on the VGG16-narrow
                                                             checkpoints, hardware geometry per build, weight sets
  doc/experiments/2026-12-10_sparsity_sweep/rtl/<v>_<m>.json RTL cycles of the unstructured variants (Verilator)
  doc/experiments/2026-12-10_sparsity_sweep/eval/<v>.json    weight zero share of the variants
Typed in, with their source: the per-pass composition of four VGG16-narrow layers (doc/experiments/
2026-12-10_fsm_overlap.md, section 3). The per-pass scenarios and the network estimate are computed here from it and
are labelled as estimates in the document.

    ~/tools/docenv/bin/python tools/report/make_nm0_proposal_2026-12-17.py [--figures]
Output: doc/reports/2026-12-17_DeXuat_NM0/DeXuat_NM0_OpenEye_2026-12-17.docx and the figure PNGs next to it.
"""

import importlib.util
import json
import os
import random
import sys

import matplotlib
matplotlib.use("Agg")
from docx import Document  # noqa: E402
from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402
from docx.shared import Cm, Pt  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Polygon, Rectangle  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_progress_report import bullets, para, table  # noqa: E402

_spec = importlib.util.spec_from_file_location("cwe", os.path.join(REPO, "src", "open_eye", "conv_wght_encoding.py"))
cwe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cwe)        # the repository's CSC weight encoder (pure Python)

EXP = os.path.join(REPO, "doc", "experiments")
ANALYSIS = os.path.join(EXP, "2026-12-17_nm0_proposal", "analysis.json")
SWEEP = os.path.join(EXP, "2026-12-10_sparsity_sweep")
OUT_DIR = os.path.join(REPO, "doc", "reports", "2026-12-17_DeXuat_NM0")
OUT = os.path.join(OUT_DIR, "DeXuat_NM0_OpenEye_2026-12-17.docx")
DATE = "17/12/2026"
TAG = "2026-12-17"

# Per pass, VGG16-narrow on the MNIST platform (CR2 CC2 X4 Y3), trained model, image 0, mode (1,1):
# doc/experiments/2026-12-10_fsm_overlap.md section 3 (probe, Icarus). wght / iact sends run in parallel, the MAC
# never overlaps them; "other" = pass length - wght send - MAC (pass start, end, waits); the psum read of a pass
# overlaps the sends of the next one.
PASSES = {  # layer: (passes, pass cycles, wght send, iact send, MAC, psum read)
    "L0": (128, 244, 98, 72, 70, 16), "L3": (512, 205, 98, 72, 88, 16),
    "L7": (256, 164, 98, 72, 51, 16), "L11": (64, 152, 98, 72, 38, 16)}
HW_LAYER = [0, 1, 3, 4, 6, 7, 8, 10, 11, 12, 13, 14, 15]     # hardware index of the 13 convs (pools in between)

# Colours: the dataviz reference palette, categorical slots in their fixed order (blue, orange, aqua: validated
# all-pairs in light mode); text in the text inks only; diagram boxes in light tints with ink text.
SURFACE, INK, INK_2, MUTED, GRID_C, AXIS = "#ffffff", "#191919", "#666666", "#9a9a9a", "#ebebeb", "#d0d0d0"
S1, S2, S3 = "#257de0", "#f47230", "#00b894"
T_BLUE, T_AQUA, T_ORANGE, T_GRAY, T_PE = "#dbe9fa", "#d7f3ec", "#fde2d4", "#ececec", "#f6f6f6"
ZERO_CELL = "#ffffff"


def fmt(n):
    return f"{int(round(n)):,}".replace(",", ".")


def num(x, digits=1):
    return f"{x:,.{digits}f}".replace(",", "X").replace(".", ",").replace("X", ".").replace("-", "−")


def signed(x, digits=0):
    """x in %: '+67 %', '−40 %', '0 %'."""
    r = round(x, digits)
    return ("+" if r > 0 else "") + num(r, digits) + " %"


def pct(x, digits=1):
    return num(100 * x, digits) + " %"


def load(path):
    return json.load(open(path)) if os.path.exists(path) else None


def new_figure(w, h, rows=1, cols=1, **kw):
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8.5})
    fig, axes = plt.subplots(rows, cols, figsize=(w, h), dpi=200, **kw)
    fig.patch.set_facecolor(SURFACE)
    return fig, axes


def style_axes(ax, grid_axis="y"):
    ax.set_facecolor(SURFACE)
    ax.tick_params(colors=INK_2, length=0, labelsize=6.6)
    ax.tick_params(which="minor", length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(AXIS)
    for a in ({"both": "xy"}.get(grid_axis, grid_axis) or ""):
        getattr(ax, a + "axis").grid(True, color=GRID_C, linewidth=0.6)
    ax.set_axisbelow(True)


def canvas(w, h, xmax, ymax):
    fig, ax = new_figure(w, h)
    ax.set_xlim(0, xmax)
    ax.set_ylim(0, ymax)
    ax.axis("off")
    return fig, ax


def box(ax, x, y, w, h, text, fc, ec=INK_2, size=7.0, bold=False, color=INK, lw=0.8, ha="center", ls="-"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.0,rounding_size=0.08", fc=fc, ec=ec, lw=lw,
                                ls=ls))
    tx = x + w / 2 if ha == "center" else x + 0.1
    ax.text(tx, y + h / 2, text, ha=ha, va="center", fontsize=size, color=color,
            fontweight="bold" if bold else "normal", linespacing=1.3)


def arrow(ax, x0, y0, x1, y1, text=None, size=6.4, color=INK_2, rad=0.0, tx=None, ty=None, ha="center", va="bottom",
          ls="-"):
    ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle="-|>", mutation_scale=8, color=color, lw=0.9,
                                 connectionstyle=f"arc3,rad={rad}", shrinkA=0, shrinkB=0, ls=ls))
    if text:
        ax.text(tx if tx is not None else (x0 + x1) / 2, ty if ty is not None else (y0 + y1) / 2 + 0.08, text,
                fontsize=size, color=INK_2, ha=ha, va=va, linespacing=1.25)


def badge(ax, x, y, n, size=6.5):
    ax.add_patch(plt.Circle((x, y), 0.19, fc=INK, ec=INK, zorder=5))
    ax.text(x, y, str(n), ha="center", va="center", fontsize=size, color=SURFACE, fontweight="bold", zorder=6)


def save(fig, path):
    fig.savefig(path, bbox_inches="tight", facecolor=SURFACE)
    plt.close(fig)


def words_of(col):
    return -(-len(cwe.column_entries(list(col))) // 2)


# ====================================================================================== overview figures
def fig_overview(path):
    """The whole proposal as a flow: training, toolchain, hardware; every step numbered with its section."""
    fig, ax = canvas(7.6, 5.6, 16.6, 12.2)
    lanes = [("Huấn luyện\n(PyTorch)", 8.35, 11.9, T_AQUA), ("Toolchain\n(Python)", 4.45, 8.0, T_BLUE),
             ("Phần cứng\n(RTL)", 0.25, 4.1, T_ORANGE)]
    for name, y0, y1, fc in lanes:
        ax.add_patch(Rectangle((0.1, y0), 16.4, y1 - y0, fc="#fafafa", ec=AXIS, lw=0.6))
        ax.add_patch(Rectangle((0.1, y0), 1.0, y1 - y0, fc=fc, ec=AXIS, lw=0.6))
        ax.text(0.6, (y0 + y1) / 2, name, rotation=90, ha="center", va="center", fontsize=6.8, color=INK,
                fontweight="bold", linespacing=1.2)
    xs = [1.5, 5.3, 9.1, 12.9]
    W_, H_ = 3.3, 1.75

    def step(n, x, y, text, fc, ls="-", ec=INK_2):
        box(ax, x, y, W_, H_, text, fc, size=6.2, ls=ls, ec=ec)
        badge(ax, x + 0.05, y + H_ - 0.05, n, size=6.0)

    ya, yb, yc = 9.45, 5.6, 1.45
    step(1, xs[0], ya, "Model dense\nđã huấn luyện\n(VGG16-narrow: 90,72 %)", SURFACE)
    step(2, xs[1], ya, "Lấy nhóm cột từ cấu hình\nphần cứng: K, M0\n(filter nào chung một cột)", T_AQUA)
    step(3, xs[2], ya, "Chiếu về quy tắc cột:\ngiữ vị trí cuối +\n2W − 1 giá trị |w| lớn nhất", T_AQUA)
    step(4, xs[3], ya, "Huấn luyện lại với mặt nạ\n(fine-tune cho 50 %,\nSR-STE cho 25 %)", T_AQUA)
    step(5, xs[3], yb, "Đổi nhãn filter cho bản\ndựng đích (mặt nạ lồng\nnếu M0 nhỏ hơn)", T_BLUE)
    step(6, xs[2], yb, "Xuất ONNX → onnx2model:\ngộp BatchNorm,\nlượng tử int8", T_BLUE)
    step(7, xs[1], yb, "Mã hoá CSC; độ dài khối\n= khối mã hoá dài nhất\n(phương án C)", T_BLUE)
    step(8, xs[0], yb, "Luồng DMA:\nkhối weight mỗi PE\n96 → 48 / 24 word", T_BLUE)
    step(9, xs[0], yc, "DMA, bộ đệm weight:\n−50 / −75 % word", T_ORANGE)
    step(10, xs[1], yc, "Gửi weight mỗi lượt:\n98 → 50 / 26 chu kỳ\n(ẩn dưới gửi iact 72)", T_ORANGE)
    step(11, xs[2], yc, "MAC: mọi cột cùng số\nbeat, các PE cân bằng;\nlượt 205 → 135 / 113", T_ORANGE)
    step(12, xs[3], yc, "Sau này (sửa RTL):\nđệm đôi SPad iact,\ngiữ weight trong PE", SURFACE, ls="--")
    for i in range(3):
        arrow(ax, xs[i] + W_, ya + H_ / 2, xs[i + 1], ya + H_ / 2)
        arrow(ax, xs[3 - i], yb + H_ / 2, xs[2 - i] + W_, yb + H_ / 2)
        arrow(ax, xs[i] + W_, yc + H_ / 2, xs[i + 1], yc + H_ / 2, ls="--" if i == 2 else "-")
    arrow(ax, xs[3] + W_ / 2, ya - 0.02, xs[3] + W_ / 2, yb + H_ + 0.02)
    arrow(ax, xs[0] + W_ / 2, yb - 0.02, xs[0] + W_ / 2, yc + H_ + 0.02)
    gx, gy = xs[0] + W_ / 2, (yb + yc + H_) / 2
    ax.add_patch(Polygon([[gx - 0.32, gy], [gx, gy + 0.32], [gx + 0.32, gy], [gx, gy - 0.32]], closed=True,
                         fc=T_ORANGE, ec=INK_2, lw=0.8, zorder=4))
    ax.text(gx + 0.5, gy, "cổng P1: RTL khớp từng bit khi khối ngắn hơn dense (chưa kiểm)", fontsize=6.0,
            color=INK, va="center")
    ax.text(16.45, 8.15, "không sửa RTL ở bước 1–11", fontsize=5.8, color=INK_2, ha="right", va="center")
    ax.text(16.45, 0.05, "số ở hàng phần cứng: ước lượng cho 50 % / 25 % weight khác 0, lượt kiểu L3", fontsize=5.6,
            color=INK_2, ha="right", va="bottom")
    save(fig, path)


def fig_before_after(path):
    """One PE, one pass: block and pass timeline today vs under the column rule (estimates for the rule)."""
    n, total, w0, i0, mac0, psum = PASSES["L3"]
    other = total - w0 - mac0
    fig, ax = canvas(7.6, 2.9, 16.6, 6.2)
    ax.text(2.7, 5.85, "Khối weight của một PE (12 cột)", fontsize=6.6, color=INK, fontweight="bold",
            va="center")
    ax.text(9.3, 5.85, "Một lượt (chu kỳ)", fontsize=6.6, color=INK, fontweight="bold", va="center")
    rows = [("Hôm nay\n(đo)", 1.0, 8), ("Quy tắc 50 %\n(ước lượng)", 0.5, 4), ("Quy tắc 25 %\n(ước lượng)", 0.25, 2)]
    sw, sc = 0.042, 0.031          # units per word, per cycle
    for k, (name, f, wpc) in enumerate(rows):
        y = 4.55 - k * 1.65
        ax.text(0.1, y + 0.3, name, fontsize=6.4, color=INK, va="center", linespacing=1.2)
        for c in range(12):
            ax.add_patch(Rectangle((2.7 + c * wpc * sw, y), wpc * sw, 0.6, fc=T_BLUE if c % 2 == 0 else T_AQUA,
                                   ec=SURFACE, lw=0.6))
        ax.text(2.7 + 12 * wpc * sw + 0.15, y + 0.3, f"{12 * wpc} word", fontsize=6.2, color=INK, va="center")
        wsend = 96 * f + 2
        start = max(wsend, i0) if f < 1 else w0
        mac = mac0 * f
        x0 = 9.3
        ax.add_patch(Rectangle((x0, y + 0.33), wsend * sc, 0.27, fc=S1, ec="none"))
        ax.add_patch(Rectangle((x0, y), i0 * sc, 0.27, fc=S2, ec="none"))
        ax.add_patch(Rectangle((x0 + start * sc, y), mac * sc, 0.6, fc=S3, ec="none"))
        ax.add_patch(Rectangle((x0 + (start + mac) * sc, y), other * sc, 0.6, fc=T_GRAY, ec="none"))
        tot = start + mac + other
        ax.text(x0 + tot * sc + 0.15, y + 0.3, f"{fmt(tot)}", fontsize=6.8, color=INK, va="center",
                fontweight="bold")
        arrow(ax, 8.35, y + 0.3, 9.1, y + 0.3)
    handles = [Rectangle((0, 0), 1, 1, fc=S1), Rectangle((0, 0), 1, 1, fc=S2), Rectangle((0, 0), 1, 1, fc=S3),
               Rectangle((0, 0), 1, 1, fc=T_GRAY)]
    ax.legend(handles, ["gửi weight", "gửi iact (song song)", "MAC", "khởi động / kết thúc"], frameon=False,
              fontsize=5.9, ncol=4, loc="lower right", bbox_to_anchor=(1.0, -0.06))
    ax.text(0.1, 0.12, "Mỗi ô màu = 1 cột.", fontsize=5.9, color=INK_2, va="center")
    save(fig, path)


# ====================================================================================== theory figures (generic)
def cuboid(ax, x, y, w, h, d, fc, ec=INK_2, lw=0.8, side=None):
    """Front face (x, y, w, h); depth d drawn up and to the right."""
    dx, dy = 0.55 * d, 0.45 * d
    side = side or fc
    ax.add_patch(Polygon([[x, y + h], [x + dx, y + h + dy], [x + w + dx, y + h + dy], [x + w, y + h]], closed=True,
                         fc=side, ec=ec, lw=lw))
    ax.add_patch(Polygon([[x + w, y], [x + w + dx, y + dy], [x + w + dx, y + h + dy], [x + w, y + h]], closed=True,
                         fc=side, ec=ec, lw=lw))
    ax.add_patch(Rectangle((x, y), w, h, fc=fc, ec=ec, lw=lw))
    return dx, dy


def fig_conv(path):
    fig, ax = canvas(7.6, 3.1, 16.0, 6.6)
    dx, dy = cuboid(ax, 0.6, 1.7, 3.0, 3.0, 1.8, T_AQUA, side="#c3ebe0")
    ax.add_patch(Rectangle((0.75, 3.55), 1.0, 1.0, fc="none", ec=S1, lw=1.6))
    ax.text(2.1, 5.85, "Activation vào a\nC × H × W", ha="center", fontsize=7, color=INK)
    ax.text(0.4, 3.2, "H", ha="right", va="center", fontsize=6.8, color=INK_2)
    ax.text(2.1, 1.45, "W", ha="center", va="top", fontsize=6.8, color=INK_2)
    ax.text(3.6 + dx / 2 + 0.2, 1.7 + dy / 2 - 0.1, "C", fontsize=6.8, color=INK_2)
    ax.text(1.25, 3.05, "cửa sổ\nC × R × S", ha="center", va="top", fontsize=5.8, color=INK)
    ax.text(5.05, 3.4, "⊛", ha="center", va="center", fontsize=15, color=INK)
    for k in range(3):
        cuboid(ax, 6.0 + k * 0.45, 3.9 - k * 0.75, 1.0, 1.0, 1.8, T_BLUE if k else "#c7dcf6", side="#c7dcf6")
    ax.text(7.1, 5.85, "M filter w\nmỗi filter C × R × S", ha="center", fontsize=7, color=INK)
    ax.text(8.0, 1.35, "… M filter", ha="center", fontsize=6.2, color=INK_2)
    ax.text(9.7, 3.4, "=", ha="center", va="center", fontsize=15, color=INK)
    dx, dy = cuboid(ax, 10.5, 1.9, 2.5, 2.5, 1.8, T_ORANGE, side="#f9cfb9")
    ax.add_patch(Rectangle((10.6, 3.95), 0.35, 0.35, fc=S1, ec=S1))
    ax.text(11.75 + 0.5, 5.85, "Activation ra o\nM × E × F", ha="center", fontsize=7, color=INK)
    ax.text(11.0, 3.75, "1 điểm ra", ha="left", va="top", fontsize=5.8, color=INK)
    ax.text(13.0 + dx / 2 + 0.25, 1.9 + dy / 2 - 0.1, "M", fontsize=6.8, color=INK_2)
    ax.text(0.2, 0.55, "o[m, y, x] = Σc Σr Σs  w[m, c, r, s] · a[c, y + r, x + s]        "
            "số MAC của layer = M · C · R · S · E · F", fontsize=7, color=INK, va="center")
    ax.text(0.2, 0.05, "Nếu w = 0 hoặc a = 0 thì tích bằng 0: MAC đó bỏ được mà kết quả không đổi.", fontsize=6.6,
            color=INK_2, va="center")
    save(fig, path)


def fig_granularity(path):
    rng = random.Random(21)
    R_, C_ = 8, 16
    dense = [[1] * C_ for _ in range(R_)]
    unst = [[0] * C_ for _ in range(R_)]
    for r, c in rng.sample([(r, c) for r in range(R_) for c in range(C_)], 64):
        unst[r][c] = 1
    nm = [[0] * C_ for _ in range(R_)]
    for r in range(R_):
        for g in range(4):
            for c in rng.sample(range(4), 2):
                nm[r][g * 4 + c] = 1
    blk = [[0] * C_ for _ in range(R_)]
    for b in rng.sample([(i, j) for i in range(4) for j in range(8)], 16):
        for r in range(2):
            for c in range(2):
                blk[b[0] * 2 + r][b[1] * 2 + c] = 1
    rows_keep = rng.sample(range(R_), 4)
    filt = [[1 if r in rows_keep else 0] * C_ for r in range(R_)]
    panels = [("Dense", dense, None), ("Không cấu trúc", unst, None), ("N:M (2:4 dọc hàng)", nm, 4),
              ("Khối 2 × 2", blk, 2), ("Bỏ cả filter", filt, None)]
    fig, ax = canvas(7.6, 2.3, 20.4, 4.4)
    cw, ch = 0.22, 0.3
    for k, (title, grid, sep) in enumerate(panels):
        x0, y0 = 0.6 + k * 4.0, 1.3
        for r in range(R_):
            for c in range(C_):
                ax.add_patch(Rectangle((x0 + c * cw, y0 + (R_ - 1 - r) * ch), cw, ch, fc=S1 if grid[r][c] else ZERO_CELL,
                                       ec=AXIS, lw=0.3))
        if sep:
            for c in range(sep, C_, sep):
                ax.plot([x0 + c * cw] * 2, [y0, y0 + R_ * ch], color=INK, lw=0.8)
            if sep == 2:
                for r in range(2, R_, 2):
                    ax.plot([x0, x0 + C_ * cw], [y0 + r * ch] * 2, color=INK, lw=0.8)
        ax.text(x0 + C_ * cw / 2, y0 + R_ * ch + 0.25, title, ha="center", fontsize=6.8, color=INK)
        ax.text(x0 + C_ * cw / 2, y0 - 0.2, "100 % khác 0" if k == 0 else "50 % khác 0", ha="center", va="top", fontsize=6.0,
                color=INK_2)
    ax.text(0.45, 1.3 + R_ * ch / 2, "filter", rotation=90, ha="right", va="center", fontsize=6.0, color=INK_2)
    ax.add_patch(FancyArrowPatch((4.6, 0.35), (20.0, 0.35), arrowstyle="<|-|>", mutation_scale=8, color=INK_2, lw=0.9))
    ax.text(4.6, 0.05, "linh hoạt: giữ độ chính xác tốt nhất", fontsize=6.2, color=INK, va="top")
    ax.text(20.0, 0.05, "đều: dễ tăng tốc, mất độ chính xác nhiều hơn", fontsize=6.2, color=INK, va="top", ha="right")
    save(fig, path)


def fig_formats(path):
    v = [0, 0, 5, 0, 0, 3, 0, 0, 0, 7, 2, 0]
    nz = [(i, x) for i, x in enumerate(v) if x]
    fig, ax = canvas(7.6, 3.6, 16.0, 7.7)
    x0, cw = 3.4, 0.55

    def cells(y, items, fc_fn, size=6.4, w=cw):
        for k, t in enumerate(items):
            ax.add_patch(Rectangle((x0 + k * w, y), w, 0.55, fc=fc_fn(k, t), ec=AXIS, lw=0.5))
            ax.text(x0 + k * w + w / 2, y + 0.27, str(t), ha="center", va="center", fontsize=size, color=INK)

    ax.text(0.1, 7.0, "Vector weight", fontsize=6.8, color=INK, va="center", fontweight="bold")
    cells(6.75, v, lambda k, t: T_BLUE if t else ZERO_CELL)
    for k in range(len(v)):
        ax.text(x0 + k * cw + cw / 2, 7.45, str(k), ha="center", va="center", fontsize=5.4, color=INK_2)
    rows = [("Dense", v, "12 × 8 = 96 bit"),
            ("Bitmap", None, "12 × 1 + 4 × 8 = 44 bit"),
            ("Toạ độ (giá trị, vị trí)", [f"{x},{i}" for i, x in nz], "4 × (8 + 4) = 48 bit"),
            ("Run-length (giá trị,\nsố 0 đứng trước)", None, "4 × (8 + 4) = 48 bit")]  # length of v known
    y = 5.6
    for name, items, bits in rows:
        ax.text(0.1, y + 0.27, name, fontsize=6.6, color=INK, va="center")
        if name == "Dense":
            cells(y, items, lambda k, t: T_BLUE if t else T_GRAY)
        elif name == "Bitmap":
            cells(y, [1 if x else 0 for x in v], lambda k, t: T_AQUA)
            for k, (_i, x) in enumerate(nz):
                ax.add_patch(Rectangle((x0 + 12 * cw + 0.25 + k * cw, y), cw, 0.55, fc=T_BLUE, ec=AXIS, lw=0.5))
                ax.text(x0 + 12 * cw + 0.25 + k * cw + cw / 2, y + 0.27, str(x), ha="center", va="center", fontsize=6.4,
                        color=INK)
        elif items:
            cells(y, items, lambda k, t: T_BLUE, w=1.0)
        else:
            prev, out = 0, []
            for i, x in nz:
                out.append(f"{x},{i - prev}")
                prev = i + 1
            cells(y, out, lambda k, t: T_BLUE, w=1.0)
        ax.text(15.9, y + 0.27, bits, fontsize=6.4, color=INK, va="center", ha="right")
        y -= 1.05
    ax.text(x0 + 12 * cw + 0.25, 6.25 - 1.05 + 0.02, "giá trị khác 0", fontsize=5.6, color=INK_2)
    ax.text(0.1, 1.1, "Metadata = phần chỉ vị trí (mặt nạ, chỉ số, số 0 đứng trước). Dày thì bitmap rẻ; thưa thì "
            "toạ độ / run-length rẻ.", fontsize=6.3, color=INK, va="center")
    ax.text(0.1, 0.5, "CSC (compressed sparse column) = run-length cho từng cột của ma trận + mảng địa chỉ cột. Eyeriss v2 "
            "và OpenEye dùng CSC.", fontsize=6.3, color=INK, va="center")
    save(fig, path)


def fig_dataflow(path):
    fig, ax = canvas(7.6, 3.9, 16.4, 8.5)
    box(ax, 0.2, 6.9, 2.8, 1.0, "DRAM (ngoài chip)\nlớn, chậm, tốn năng lượng", T_GRAY, size=6.0)
    box(ax, 0.2, 5.1, 2.8, 1.0, "Bộ đệm chung (GLB)\nSRAM trên chip", T_BLUE, size=6.0)
    arrow(ax, 1.6, 6.9, 1.6, 6.1)
    gx, gy, s_, g = 4.0, 4.6, 0.85, 0.12
    for r in range(3):
        for c in range(3):
            ax.add_patch(FancyBboxPatch((gx + c * (s_ + g), gy + r * (s_ + g)), s_, s_,
                                        boxstyle="round,pad=0,rounding_size=0.06", fc=T_PE, ec=INK_2, lw=0.7))
            ax.text(gx + c * (s_ + g) + s_ / 2, gy + r * (s_ + g) + s_ / 2, "PE", ha="center", va="center",
                    fontsize=5.8, color=INK)
    ax.text(gx + 1.45, gy + 3 * (s_ + g) + 0.15, "mảng PE", ha="center", fontsize=6.6, color=INK)
    arrow(ax, 3.0, 5.6, gx - 0.05, 5.6, "NoC", size=5.8, ty=5.68)
    # zoom of one PE
    ax.add_patch(FancyBboxPatch((0.2, 0.3), 7.2, 3.5, boxstyle="round,pad=0,rounding_size=0.1", fc=T_PE, ec=INK_2,
                                lw=0.8, ls="--"))
    ax.plot([gx, 0.2], [gy, 3.8], color=MUTED, lw=0.7, ls=":")
    ax.plot([gx + s_, 7.4], [gy, 3.8], color=MUTED, lw=0.7, ls=":")
    ax.text(0.4, 3.45, "Một PE", fontsize=6.6, color=INK, fontweight="bold", va="center")
    box(ax, 0.4, 2.1, 2.1, 0.9, "SPad weight", T_BLUE, size=6.0)
    box(ax, 0.4, 0.6, 2.1, 0.9, "SPad activation", T_AQUA, size=6.0)
    box(ax, 3.4, 1.2, 1.3, 1.2, "×  +", T_ORANGE, size=9, bold=True)
    box(ax, 5.4, 1.35, 1.8, 0.9, "SPad psum", T_GRAY, size=6.0)
    arrow(ax, 2.5, 2.55, 3.4, 2.0)
    arrow(ax, 2.5, 1.05, 3.4, 1.6)
    arrow(ax, 4.7, 1.8, 5.4, 1.8)
    ax.add_patch(FancyArrowPatch((6.3, 1.35), (4.05, 1.2), arrowstyle="-|>", mutation_scale=7, color=INK_2, lw=0.8,
                                 connectionstyle="arc3,rad=-0.5"))
    ax.text(0.4, 4.6, "Dữ liệu được dùng lại nhiều\nlần ở gần MAC → ít đọc DRAM", fontsize=6.0, color=INK_2)
    # row-stationary
    ax.plot([8.1, 8.1], [0.2, 8.2], color=AXIS, lw=0.8)
    ax.text(12.3, 8.25, "Dataflow row-stationary (Eyeriss)", ha="center", fontsize=6.8, color=INK, fontweight="bold")
    rx, ry, rs, rg = 10.0, 3.15, 1.1, 0.16
    for r in range(3):
        for e in range(3):
            x = rx + e * (rs + rg)
            y = ry + (2 - r) * (rs + rg)
            ax.add_patch(FancyBboxPatch((x, y), rs, rs, boxstyle="round,pad=0,rounding_size=0.06",
                                        fc=[T_BLUE, T_AQUA, T_ORANGE][(r + e) % 3], ec=INK_2, lw=0.7))
            ax.text(x + rs / 2, y + rs / 2, f"w hàng {r}\na hàng {r + e}", ha="center", va="center", fontsize=5.5,
                    color=INK, linespacing=1.25)
        ax.text(rx - 0.15, ry + (2 - r) * (rs + rg) + rs / 2, f"filter\nhàng {r} →", ha="right", va="center",
                fontsize=5.6, color=INK_2)
    for e in range(3):
        x = rx + e * (rs + rg) + rs / 2
        arrow(ax, x, ry + 3 * (rs + rg) - rg + 0.02, x, ry + 3 * (rs + rg) + 0.3)
        ax.text(x, ry + 3 * (rs + rg) + 0.36, f"Σ\nhàng ra {e}", ha="center", va="bottom", fontsize=5.6, color=INK)
    ax.text(8.4, 2.75, "• PE (r, e): tích chập 1D giữa hàng r của filter và hàng r + e của activation",
            fontsize=5.9, color=INK)
    ax.text(8.4, 2.2, "• hàng filter đứng yên trong PE (dùng lại cho cả hàng)", fontsize=5.9, color=INK)
    ax.text(8.4, 1.65, "• hàng activation đi theo đường chéo (cùng màu = cùng hàng a)", fontsize=5.9, color=INK)
    ax.text(8.4, 1.1, "• psum cộng dọc cột PE → một hàng output", fontsize=5.9, color=INK)
    ax.text(8.4, 0.55, "• Eyeriss v2: PE chia cụm, mạng nối linh hoạt, PE đọc thẳng CSC", fontsize=5.9, color=INK)
    save(fig, path)


def fig_imbalance(path):
    fig, axes = new_figure(7.6, 2.2, 1, 2, gridspec_kw={"wspace": 0.35})
    for ax, (title, work) in zip(axes, (("Không cấu trúc: số giá trị khác 0 mỗi PE khác nhau", [9, 4, 7, 5]),
                                        ("N:M / khối giới hạn: mỗi PE cùng số", [6, 6, 6, 6]))):
        top = max(work)
        for k, wv in enumerate(work):
            ax.barh(k, wv, height=0.6, color=S1, edgecolor=SURFACE, linewidth=1)
            if wv < top:
                ax.barh(k, top - wv, left=wv, height=0.6, color=SURFACE, edgecolor=MUTED, hatch="////", linewidth=0.6)
            ax.text(wv - 0.25, k, str(wv), ha="right", va="center", fontsize=6.4, color=SURFACE)
        ax.axvline(top, color=INK_2, ls=":", lw=0.9)
        ax.text(top + 0.15, -0.42, f"lượt xong lúc {top}", fontsize=6.2, color=INK, va="center")
        ax.set_yticks(range(4))
        ax.set_yticklabels([f"PE {k}" for k in range(4)], fontsize=6.4, color=INK)
        ax.set_ylim(3.6, -0.8)
        ax.set_xlim(0, 12.5)
        ax.set_xlabel("chu kỳ (= số giá trị khác 0)", fontsize=6.6, color=INK_2)
        ax.set_title(f"{title}\ntổng {sum(work)}", fontsize=6.8, color=INK, loc="left")
        style_axes(ax, "x")
    fig.legend([Rectangle((0, 0), 1, 1, fc=S1), Rectangle((0, 0), 1, 1, fc=SURFACE, ec=MUTED, hatch="////")],
               ["làm việc", "chờ PE chậm nhất"], frameon=False, fontsize=6.2, loc="lower center", ncol=2,
               bbox_to_anchor=(0.5, -0.1))
    save(fig, path)


def fig_nm(path):
    fig, ax = canvas(7.6, 4.6, 16.0, 9.7)
    cw = 0.62

    def row(x0, y, vals, fc_fn, w=cw, size=6.2, txt=None, bold_edges=()):
        for k, v in enumerate(vals):
            ax.add_patch(Rectangle((x0 + k * w, y), w, 0.55, fc=fc_fn(k, v), ec=INK if k in bold_edges else AXIS,
                                   lw=1.2 if k in bold_edges else 0.5))
            t = txt(k, v) if txt else (str(v) if v else "")
            ax.text(x0 + k * w + w / 2, y + 0.27, t, ha="center", va="center", fontsize=size, color=INK)

    # (a) N:M
    ax.text(0.1, 9.35, "a) N:M (ví dụ 2:4): mỗi nhóm 4 vị trí liên tiếp có nhiều nhất 2 giá trị khác 0", fontsize=6.8,
            color=INK, fontweight="bold")
    w = [0.9, 0, 0, -0.7, 0, 0.8, -0.6, 0]
    row(0.3, 8.2, w, lambda k, v: T_BLUE if v else ZERO_CELL, txt=lambda k, v: num(v, 1) if v else "")
    ax.plot([0.3 + 4 * cw] * 2, [8.1, 8.85], color=INK, lw=1.1)
    ax.text(0.3 + 2 * cw, 7.95, "nhóm 0", ha="center", va="top", fontsize=5.6, color=INK_2)
    ax.text(0.3 + 6 * cw, 7.95, "nhóm 1", ha="center", va="top", fontsize=5.6, color=INK_2)
    arrow(ax, 5.5, 8.47, 6.3, 8.47, "nén", size=5.8, ty=8.55)
    row(6.5, 8.55, [v for v in w if v], lambda k, v: T_BLUE, txt=lambda k, v: num(v, 1))
    ax.text(6.5 + 4 * cw + 0.15, 8.82, "giá trị", fontsize=5.8, color=INK_2, va="center")
    row(6.5, 7.85, [0, 3, 1, 2], lambda k, v: T_AQUA, txt=lambda k, v: str(v))
    ax.text(6.5 + 4 * cw + 0.15, 8.12, "chỉ số 2 bit\ntrong nhóm", fontsize=5.8, color=INK_2, va="center")
    box(ax, 11.2, 7.75, 4.6, 1.4, "Phần cứng: chỉ số chọn activation\ntương ứng (mux) → nhân đúng 2\nlần mỗi nhóm, mọi "
        "nhóm như nhau", T_ORANGE, size=6.0)
    # (b) DBB
    ax.text(0.1, 6.75, "b) Khối giới hạn mật độ (DBB, S2TA): khối 8 vị trí có nhiều nhất 3 giá trị khác 0 (cận trên)",
            fontsize=6.8, color=INK, fontweight="bold")
    blocks = [([1, 0, 0, 1, 0, 0, 1, 0], "3 ✓"), ([0, 1, 0, 0, 0, 1, 0, 0], "2 ✓"), ([0, 0, 0, 0, 1, 0, 0, 0], "1 ✓"),
              ([1, 1, 0, 1, 0, 0, 1, 0], "4 ✗")]
    for k, (b, verdict) in enumerate(blocks):
        x0 = 0.3 + k * 3.95
        for j, v in enumerate(b):
            ax.add_patch(Rectangle((x0 + j * 0.36, 5.55), 0.36, 0.5, fc=S1 if v else ZERO_CELL, ec=AXIS, lw=0.5))
        ax.text(x0 + 8 * 0.36 + 0.15, 5.8, verdict, fontsize=6.6, color=INK, va="center", fontweight="bold")
    ax.text(0.3, 5.1, "Phần cứng cấp chỗ cho 3 giá trị mỗi khối; khối có ít hơn thì để trống chỗ thừa. S2TA áp cho cả "
            "weight và activation (A-DBB).", fontsize=6.0, color=INK_2, va="center")
    # (c) hierarchical / nested
    ax.text(0.1, 4.35, "c) Phân cấp / lồng nhau (HighLight): ghép nhiều mức", fontsize=6.8, color=INK, fontweight="bold")
    cells16 = [1, 0, 1, 0, 0, 0, 0, 0, 0, 1, 0, 1, 0, 0, 0, 0]
    keep_blocks = {0, 2}
    for j, v in enumerate(cells16):
        blk = j // 4
        ax.add_patch(Rectangle((0.3 + j * 0.36, 3.15), 0.36, 0.5, fc=S1 if v else (ZERO_CELL if blk in keep_blocks
                                                                                       else T_GRAY), ec=AXIS, lw=0.5))
    for b in range(4):
        ax.add_patch(Rectangle((0.3 + b * 4 * 0.36, 3.15), 4 * 0.36, 0.5, fc="none",
                               ec=INK if b in keep_blocks else MUTED, lw=1.2 if b in keep_blocks else 0.6))
    ax.text(0.3, 2.85, "mức 1: giữ 2 trong 4 khối; mức 2: 2:4 trong khối giữ\n→ mật độ 2/4 × 2/4 = 25 %", fontsize=6.0,
            color=INK, va="top")
    half = [1, 0, 1, 0, 0, 1, 1, 0, 0, 0, 1, 0, 1, 1, 0, 0]
    x1 = 8.4
    for j, v in enumerate(half):
        ax.add_patch(Rectangle((x1 + j * 0.36, 3.15), 0.36, 0.5, fc=S1 if v else ZERO_CELL, ec=AXIS, lw=0.5))
    ax.add_patch(Rectangle((x1, 3.15), 8 * 0.36, 0.5, fc="none", ec=INK, lw=1.2))
    ax.add_patch(Rectangle((x1 + 8 * 0.36, 3.15), 8 * 0.36, 0.5, fc="none", ec=INK, lw=1.2))
    ax.text(x1, 2.85, "lồng: mỗi nửa 8 có ≤ 4 (4:8) ⇒ cả 16 có ≤ 8 (8:16).\nMặt nạ chặt ở nhóm nhỏ dùng được cho mọi nhóm "
            "lớn chứa nó.", fontsize=6.0, color=INK, va="top")
    ax.text(0.1, 1.2, "Chiều đặt nhóm phải trùng chiều mà phần cứng đi qua weight khi tính; M lớn thì ràng buộc lỏng hơn "
            "(nhiều mặt nạ hợp lệ hơn)", fontsize=6.3, color=INK, va="center")
    ax.text(0.1, 0.65, "nên giữ độ chính xác tốt hơn ở cùng mật độ.", fontsize=6.3, color=INK, va="center")
    save(fig, path)


def fig_prune(path):
    fig, ax = canvas(7.6, 3.5, 16.0, 7.4)
    ax.text(0.1, 7.05, "a) Phép chiếu theo độ lớn (một nhóm 2:4)", fontsize=6.8, color=INK, fontweight="bold")
    w = [0.9, -0.1, 0.4, -0.7]
    keep = [1, 0, 0, 1]
    x0, cw = 2.2, 0.95
    labels = ["w", "|w|", "mặt nạ M", "w ⊙ M"]
    for r, lab in enumerate(labels):
        y = 5.9 - r * 1.2
        ax.text(x0 - 0.2, y + 0.3, lab, ha="right", va="center", fontsize=6.4, color=INK)
        for k in range(4):
            if r == 1:
                h = 0.9 * abs(w[k]) / 0.9
                ax.add_patch(Rectangle((x0 + k * cw + 0.15, y), cw - 0.3, h, fc=S1 if keep[k] else T_GRAY, ec="none"))
                continue
            val = {0: w[k], 2: keep[k], 3: w[k] if keep[k] else 0}[r]
            fc = (T_BLUE if r != 2 else (T_AQUA if keep[k] else ZERO_CELL)) if (r != 3 or keep[k]) else ZERO_CELL
            ax.add_patch(Rectangle((x0 + k * cw, y), cw, 0.6, fc=fc, ec=AXIS, lw=0.5))
            ax.text(x0 + k * cw + cw / 2, y + 0.3, num(val, 1) if r != 2 else str(val), ha="center", va="center",
                    fontsize=6.2, color=INK)
    ax.text(x0 + 4 * cw + 0.2, 4.95, "giữ 2 |w|\nlớn nhất", fontsize=6.0, color=INK_2, va="center")
    ax.text(0.1, 1.05, "M* = argmax  Σ |w| ⊙ M   với M thuộc tập mặt nạ hợp lệ", fontsize=6.6, color=INK)
    ax.text(0.1, 0.45, "Các nhóm độc lập → giải từng nhóm; N:M: giữ N |w| lớn nhất.", fontsize=6.2, color=INK_2)
    ax.plot([7.9, 7.9], [0.2, 7.3], color=AXIS, lw=0.8)
    ax.text(8.2, 7.05, "b) Lịch cắt", fontsize=6.8, color=INK, fontweight="bold")
    plans = [("Cắt một lần (one-shot)", [("huấn luyện dense", T_GRAY, 3.0), ("cắt", T_ORANGE, 0.9)],
              "rẻ, mất độ chính xác khi cắt nhiều"),
             ("Cắt rồi huấn luyện lại", [("huấn luyện dense", T_GRAY, 3.0), ("cắt", T_ORANGE, 0.9),
                                        ("huấn luyện lại, M cố định", T_BLUE, 3.3)], "hồi phục phần lớn (Han et al. 2015)"),
             ("Cắt dần / mặt nạ thay đổi", [("huấn luyện; độ thưa tăng dần, M tính lại", T_AQUA, 7.2)],
              "tốt hơn ở tỉ lệ cao (Zhu & Gupta 2017; SR-STE)")]
    for k, (name, segs, comment) in enumerate(plans):
        y = 5.65 - k * 1.75
        ax.text(8.2, y + 0.85, name, fontsize=6.4, color=INK, va="center")
        x = 8.2
        for t, fc, wd in segs:
            box(ax, x, y, wd, 0.6, t, fc, size=5.8)
            x += wd + 0.1
        ax.text(8.2, y - 0.22, comment, fontsize=5.8, color=INK_2, va="top")
    save(fig, path)


def fig_ste(path):
    fig, ax = canvas(7.6, 2.9, 16.0, 6.2)
    box(ax, 0.2, 4.3, 2.0, 0.9, "w\n(giữ dense)", T_GRAY, size=6.4)
    box(ax, 3.2, 4.3, 1.6, 0.9, "⊙ M", T_ORANGE, size=8, bold=True)
    box(ax, 5.8, 4.3, 1.6, 0.9, "w̃", T_BLUE, size=8)
    box(ax, 8.4, 4.3, 2.6, 0.9, "mạng\n(lan truyền xuôi)", T_BLUE, size=6.4)
    box(ax, 12.0, 4.3, 1.4, 0.9, "L", T_GRAY, size=8, bold=True)
    for x0, x1 in ((2.2, 3.2), (4.8, 5.8), (7.4, 8.4), (11.0, 12.0)):
        arrow(ax, x0, 4.75, x1, 4.75)
    box(ax, 2.6, 5.55, 2.8, 0.6, "M = chiếu(w), mỗi bước", T_PE, size=5.8)
    arrow(ax, 1.2, 5.2, 2.6, 5.85)
    arrow(ax, 4.0, 5.55, 4.0, 5.2)
    # backward
    ax.add_patch(FancyArrowPatch((12.7, 4.25), (6.6, 4.25), arrowstyle="-|>", mutation_scale=8, color=S2, lw=1.2,
                                 connectionstyle="arc3,rad=-0.22"))
    ax.text(9.65, 3.35, "∂L/∂w̃ (lan truyền ngược qua mạng)", fontsize=6.2, color=INK, ha="center", va="top")
    ax.add_patch(FancyArrowPatch((6.6, 4.25), (1.2, 4.25), arrowstyle="-|>", mutation_scale=8, color=S2, lw=1.2,
                                 connectionstyle="arc3,rad=-0.3"))
    ax.text(3.9, 3.25, "STE: bỏ qua ⊙ M khi đi ngược\n∂L/∂w ≈ ∂L/∂w̃", fontsize=6.2, color=INK, ha="center",
            va="top")
    ax.text(13.6, 4.75, "—— xuôi", fontsize=6.0, color=INK, va="center")
    ax.plot([13.6, 14.1], [3.95, 3.95], color=S2, lw=1.2)
    ax.text(14.2, 3.95, "ngược", fontsize=6.0, color=INK, va="center")
    ax.text(4.6, 1.55, "STE:      w ← w − η · ∂L/∂w̃                       (cả weight đang bị cắt cũng được cập nhật)",
            fontsize=6.5, color=INK, va="center")
    ax.text(4.6, 0.85, "SR-STE:  w ← w − η · ( ∂L/∂w̃ + λ (1 − M) ⊙ w )     (kéo dần weight bị cắt về 0)",
            fontsize=6.5, color=INK, va="center")
    save(fig, path)


def fig_permute(path):
    W0 = [[9, 8, 7, 6, 1, 1, 1, 1], [1, 1, 1, 1, 9, 8, 7, 6]]
    order = [0, 4, 1, 5, 2, 6, 3, 7]
    fig, ax = canvas(7.6, 2.6, 16.0, 5.5)

    def panel(x0, W, cols, title):
        total = sum(map(sum, W))
        kept = 0
        cw = 0.78
        for r, rowv in enumerate(W):
            for g in range(2):
                grp = rowv[g * 4:(g + 1) * 4]
                top = sorted(range(4), key=lambda i: -grp[i])[:2]
                for i in range(4):
                    k = g * 4 + i
                    on = i in top
                    kept += grp[i] if on else 0
                    ax.add_patch(Rectangle((x0 + k * cw, 2.6 - r * 0.75), cw, 0.65, fc=S1 if on else ZERO_CELL,
                                           ec=AXIS, lw=0.5))
                    ax.text(x0 + k * cw + cw / 2, 2.6 - r * 0.75 + 0.32, str(rowv[k]), ha="center", va="center",
                            fontsize=6.4, color=SURFACE if on else MUTED)
            ax.text(x0 - 0.12, 2.6 - r * 0.75 + 0.32, f"filter {r}", ha="right", va="center", fontsize=5.8,
                    color=INK_2)
        ax.plot([x0 + 4 * cw] * 2, [1.75, 3.35], color=INK, lw=1.1)
        for k, c in enumerate(cols):
            ax.text(x0 + k * cw + cw / 2, 3.45, f"c{c}", ha="center", va="bottom", fontsize=5.8, color=INK_2)
        ax.text(x0 + 4 * cw, 4.25, title, ha="center", fontsize=6.8, color=INK)
        ax.text(x0 + 4 * cw, 1.45, f"giữ được {kept} / {total} = {num(100 * kept / total, 0)} % tổng |w|", ha="center",
                va="top", fontsize=6.6, color=INK, fontweight="bold")

    panel(1.0, W0, range(8), "Thứ tự kênh ban đầu (2:4 theo kênh)")
    panel(9.0, [[r[c] for c in order] for r in W0], order, "Sau khi hoán vị kênh")
    ax.text(0.2, 0.35, "Hoán vị kênh vào c của layer này cùng với filter (kênh ra) của layer trước: mạng không đổi, chỉ đổi "
            "weight nào chung nhóm (Pool & Yu 2021).", fontsize=6.1, color=INK_2, va="center")
    save(fig, path)


def fig_bridge(path):
    """Two engines, two group directions: dot product along C vs one activation times a column of filters."""
    rng = random.Random(4)
    Wm = [[rng.choice([0, 0, 3, 5, 7, 2]) for _ in range(8)] for _ in range(6)]
    fig, ax = canvas(7.6, 3.6, 16.0, 7.7)
    cw, ch = 0.5, 0.45

    def matrix(x0, y0, hl_row=None, hl_col=None):
        for r in range(6):
            for c in range(8):
                v = Wm[r][c]
                ax.add_patch(Rectangle((x0 + c * cw, y0 + (5 - r) * ch), cw, ch, fc=T_BLUE if v else ZERO_CELL,
                                       ec=AXIS, lw=0.4))
                if v:
                    ax.text(x0 + c * cw + cw / 2, y0 + (5 - r) * ch + ch / 2, str(v), ha="center", va="center",
                            fontsize=5.4, color=INK)
        if hl_row is not None:
            ax.add_patch(Rectangle((x0, y0 + (5 - hl_row) * ch), 8 * cw, ch, fc="none", ec=S1, lw=1.8))
        if hl_col is not None:
            ax.add_patch(Rectangle((x0 + hl_col * cw, y0), cw, 6 * ch, fc="none", ec=S1, lw=1.8))
        ax.text(x0 - 0.15, y0 + 3 * ch, "filter m", rotation=90, ha="right", va="center", fontsize=5.8, color=INK_2)
        ax.text(x0 + 4 * cw, y0 + 6 * ch + 0.12, "kênh vào c →", ha="center", va="bottom", fontsize=5.8, color=INK_2)

    ax.text(4.0, 7.35, "Bộ nhân tích vô hướng (tensor core 2:4)", ha="center", fontsize=6.9, color=INK,
            fontweight="bold")
    matrix(1.6, 3.6, hl_row=2)
    a = [4, 0, 2, 6, 0, 1, 3, 0]
    for c, v in enumerate(a):
        ax.add_patch(Rectangle((1.6 + c * cw, 2.55), cw, ch, fc=T_AQUA if v else ZERO_CELL, ec=AXIS, lw=0.4))
        ax.text(1.6 + c * cw + cw / 2, 2.55 + ch / 2, str(v), ha="center", va="center", fontsize=5.4, color=INK)
    ax.text(1.45, 2.55 + ch / 2, "a", ha="right", va="center", fontsize=6.2, color=INK)
    ax.text(0.2, 2.1, "o[m] = Σc w[m, c] · a[c]: với một filter, phần cứng đi\ndọc hàng (chiều C) → bỏ số 0 dọc C → N:M "
            "theo C;\nchỉ số dùng để chọn activation.", fontsize=6.0, color=INK, va="top", linespacing=1.3)
    ax.plot([8.0, 8.0], [0.3, 7.5], color=AXIS, lw=0.8)
    ax.text(12.0, 7.35, "PE của Eyeriss v2 / OpenEye", ha="center", fontsize=6.9, color=INK, fontweight="bold")
    matrix(9.6, 3.6, hl_col=3)
    ax.add_patch(Rectangle((9.6 + 3 * cw, 2.55), cw, ch, fc=T_AQUA, ec=S1, lw=1.4))
    ax.text(9.6 + 3 * cw + cw / 2, 2.55 + ch / 2, "6", ha="center", va="center", fontsize=5.4, color=INK)
    ax.text(9.6 + 4 * cw + 0.15, 2.55 + ch / 2, "một activation a[c] khác 0", va="center", fontsize=5.8, color=INK_2)
    ax.text(8.2, 2.1, "a[c] nhân với cả cột w[:, c] (M0 filter), cộng vào M0\npsum → số chu kỳ = số giá trị khác 0 "
            "của cột →\nràng buộc phải đặt dọc cột, tức dọc chiều filter.", fontsize=6.0, color=INK, va="top",
            linespacing=1.3)
    ax.text(0.2, 0.35, "Cùng một ma trận weight; cái khác là chiều mà phần cứng đi qua weight cho mỗi phép tính.",
            fontsize=6.3, color=INK, va="center")
    save(fig, path)


# ====================================================================================== figures
def fig_path(path):
    """Block diagram: how a weight travels today, and where zeros help."""
    fig, ax = canvas(7.6, 3.7, 16.6, 7.4)
    box(ax, 0.1, 4.6, 2.3, 1.7, "DRAM\nweight dạng CSC\nô = giá trị 8 bit\n+ overhead 4 bit", T_GRAY, size=6.3)
    box(ax, 2.9, 4.6, 2.7, 1.7, "DMA 64 bit\nGET_WGHT gom\n5 word → 1 hàng\n288 bit", T_BLUE, size=6.3)
    box(ax, 6.1, 4.6, 3.0, 1.7, "Bộ đệm weight\n(URAM), hàng =\n12 làn × 24 bit,\ngiữ weight cả layer", T_BLUE,
        size=6.3)
    arrow(ax, 2.4, 5.45, 2.9, 5.45)
    arrow(ax, 5.6, 5.45, 6.1, 5.45)
    box(ax, 2.9, 2.0, 2.7, 1.3, "Bộ đệm activation\n(iact)", T_GRAY, size=6.3)
    box(ax, 6.1, 2.0, 3.0, 1.3, "Bộ chuyển iact\n(mỗi cluster một bộ)", T_AQUA, size=6.3)
    arrow(ax, 5.6, 2.65, 6.1, 2.65)
    ax.add_patch(FancyBboxPatch((11.2, 1.2), 3.1, 5.7, boxstyle="round,pad=0.0,rounding_size=0.1", fc=T_PE, ec=INK_2,
                                lw=0.9))
    ax.text(12.75, 6.6, "48 PE (mỗi PE)", ha="center", va="center", fontsize=7.0, color=INK, fontweight="bold")
    box(ax, 11.4, 4.5, 2.7, 1.7, "SPad weight\n192 word × 24 bit\n+ SPad địa chỉ\n(word cuối mỗi cột)", T_BLUE,
        size=6.1)
    box(ax, 11.4, 2.0, 2.7, 1.3, "SPad iact\n16 ô", T_AQUA, size=6.3)
    box(ax, 14.8, 3.0, 1.7, 2.4, "MAC\n2 phép nhân\nmỗi chu kỳ", T_ORANGE, size=6.3)
    arrow(ax, 9.1, 5.35, 11.4, 5.35, "mỗi lượt gửi lại\n96 hàng\n= 98 chu kỳ", size=6.0, ty=5.5)
    arrow(ax, 9.1, 2.65, 11.4, 2.65, "mỗi lượt\n72 chu kỳ", size=6.0, ty=2.8)
    arrow(ax, 14.1, 5.0, 14.8, 4.6)
    arrow(ax, 14.1, 2.65, 14.8, 3.5)
    badge(ax, 4.25, 6.6, 1)
    badge(ax, 10.25, 6.6, 2)
    badge(ax, 15.65, 5.75, 3)
    ax.text(0.1, 0.8, "① Khối weight của mỗi PE dài cố định (thanh ghi used_wght_per_PE, chung cho cả layer): weight "
            "bằng 0 không làm ngắn DMA hay bộ đệm.", fontsize=6.2, color=INK, va="center")
    ax.text(0.1, 0.35, "② Mỗi lượt gửi lại cả khối; trong lúc gửi, PE không nhân.     ③ Chỉ ở MAC, weight bằng 0 mới "
            "được bỏ qua.", fontsize=6.2, color=INK, va="center")
    save(fig, path)


def fig_pass(path):
    """One pass of L3 today: sends in parallel, then MAC, then the rest; the psum read overlaps the next pass."""
    n, total, w, i, mac, psum = PASSES["L3"]
    other = total - w - mac
    fig, ax = new_figure(7.2, 2.1)
    lanes = [("Gửi weight vào PE", [(0, w, S1, f"{w}")]),
             ("Gửi iact vào PE", [(0, i, S2, f"{i}")]),
             ("PE nhân (MAC)", [(w, w + mac, S3, f"{mac}")]),
             ("Khởi động, chờ, kết thúc lượt", [(w + mac, total, T_GRAY, f"{other}")]),
             ("Đọc psum", [(total, total + psum, T_GRAY, f"{psum}")])]
    for k, (name, segs) in enumerate(lanes):
        y = len(lanes) - 1 - k
        for x0, x1, c, label in segs:
            ax.barh(y, x1 - x0, left=x0, height=0.62, color=c, edgecolor=SURFACE, linewidth=1.5)
            ax.text((x0 + x1) / 2, y, label, ha="center", va="center", fontsize=6.6,
                    color=SURFACE if c in (S1, S3) else INK)
    ax.add_patch(Rectangle((0, -0.31), psum, 0.62, fc="none", ec=MUTED, ls="--", lw=0.8))
    ax.text(psum + 2, 0, "← của lượt trước, chồng lên phần gửi", ha="left", va="center", fontsize=6.0,
            color=INK_2)
    ax.axvline(total, color=INK_2, lw=0.8, ls=":")
    ax.text(total + 2, 4.45, f"lượt sau bắt đầu ({total})", fontsize=6.4, color=INK_2, va="center")
    ax.set_yticks(range(len(lanes)))
    ax.set_yticklabels([n for n, _ in reversed(lanes)], fontsize=6.8, color=INK)
    ax.set_xlim(0, total + 40)
    ax.set_xlabel("chu kỳ trong một lượt", fontsize=7, color=INK_2)
    style_axes(ax, "x")
    save(fig, path)


def fig_column(path, ex):
    """A PE's weights as columns (one per activation position) and the CSC encoding of one column."""
    rng = random.Random(7)
    grid = [[(rng.choice([0, 0] + list(range(1, 10)))) for _ in range(12)] for _ in range(16)]
    col = ex["c"]["column"]
    for j in range(16):
        grid[j][5] = col[j]
    fig, ax = canvas(7.6, 3.9, 15.6, 8.4)
    x0, y0, cw, ch = 0.9, 0.9, 0.42, 0.4
    for j in range(16):
        for p in range(12):
            v = grid[j][p]
            ax.add_patch(Rectangle((x0 + p * cw, y0 + (15 - j) * ch), cw, ch, fc=T_BLUE if v else ZERO_CELL,
                                   ec=AXIS, lw=0.5))
            if v:
                ax.text(x0 + p * cw + cw / 2, y0 + (15 - j) * ch + ch / 2, str(v), ha="center", va="center",
                        fontsize=5.0, color=INK)
    ax.add_patch(Rectangle((x0 + 5 * cw, y0), cw, 16 * ch, fc="none", ec=S1, lw=1.8))
    for j in (0, 15):
        ax.text(x0 - 0.12, y0 + (15 - j) * ch + ch / 2, f"j={j}", ha="right", va="center", fontsize=5.6, color=INK_2)
    ax.text(x0 - 0.6, y0 + 8 * ch, "M0 = 16 filter\n(vị trí j trong cột)", rotation=90, ha="center", va="center",
            fontsize=6.2, color=INK_2)
    for kx in range(3):
        ax.text(x0 + (kx * 4 + 2) * cw, y0 - 0.25, f"kx = {kx}", ha="center", va="top", fontsize=6, color=INK_2)
        ax.plot([x0 + kx * 4 * cw + 0.05, x0 + (kx * 4 + 4) * cw - 0.05], [y0 - 0.1, y0 - 0.1], color=AXIS, lw=0.8)
    ax.text(x0 + 6 * cw, y0 + 16 * ch + 0.35, "Weight của 1 PE trong 1 lượt: 12 cột\n(4 kênh × 3 vị trí kx, ở một "
            "hàng kernel)", ha="center", va="bottom", fontsize=6.4, color=INK)
    # the column, vertically, then its entries and words
    cx = 7.4
    for j, v in enumerate(col):
        ax.add_patch(Rectangle((cx, y0 + (15 - j) * ch), 0.5, ch, fc=T_BLUE if v else ZERO_CELL, ec=AXIS, lw=0.5))
        ax.text(cx + 0.25, y0 + (15 - j) * ch + ch / 2, str(v) if v else "0", ha="center", va="center", fontsize=5.4,
                color=INK if v else MUTED)
    ax.add_patch(Rectangle((cx, y0), 0.5, 16 * ch, fc="none", ec=S1, lw=1.6))
    ax.text(cx + 0.25, y0 + 16 * ch + 0.35, "1 cột", ha="center", va="bottom", fontsize=6.4, color=INK)
    arrow(ax, cx + 0.7, y0 + 8 * ch, cx + 1.6, y0 + 8 * ch, "bộ mã hoá\nCSC", size=6.0, ty=y0 + 8 * ch + 0.12)
    entries = ex["c"]["entries"]
    wx, wy = 9.4, y0 + 13 * ch
    ax.text(wx, wy + 1.15, "ô = (giá trị, overhead)\noverhead = số weight 0 bỏ qua trước ô", fontsize=6.2,
            color=INK, va="bottom")
    for k in range(0, len(entries), 2):
        y = wy - (k // 2) * 0.95
        pair = entries[k:k + 2]
        box(ax, wx, y, 3.4, 0.72, "   ".join(f"({v}, {o})" for v, o in pair), T_BLUE if k // 2 % 2 == 0 else T_AQUA,
            size=6.6)
        ax.text(wx + 3.55, y + 0.36, f"word {k // 2}  (24 bit)", fontsize=6.0, color=INK_2, va="center")
    ax.text(wx, wy - 4 * 0.95 + 0.4, "ô cuối (0, 2): ô kết thúc, phủ 2 số 0 ở đuôi cột\n"
            "→ cột này: 7 giá trị khác 0, 8 ô, 4 word", fontsize=6.2, color=INK, va="top")
    ax.text(wx, 1.2, "SPad địa chỉ ghi word cuối của mỗi cột; PE đọc cột\ncủa activation khác 0 và nhân 2 ô mỗi chu kỳ",
            fontsize=6.0, color=INK_2, va="center")
    save(fig, path)


def fig_sweep(path, rtl):
    """Measured: cycles against the weight zero share, (1,1) and (1,0); phases of (1,1) at 2.6 % and 95 % zeros."""
    names = ["base", "w50_ft", "w70_ft", "w90_ft", "w95_ft"]
    zeros = [rtl[("z", n)] for n in names]
    fig, (a, b) = new_figure(7.6, 2.7, 1, 2, gridspec_kw={"width_ratios": [1.15, 1], "wspace": 0.55})
    for mode, c, name in (("11", S1, "(1,1)\nCSC"), ("10", S2, "(1,0)\ndense")):
        ys = [rtl[(n, mode)]["total_cycles"] / 1000 for n in names]
        a.plot(zeros, ys, color=c, lw=2, marker="o", ms=4.5, markeredgecolor=SURFACE, markeredgewidth=1)
        a.text(zeros[-1] + 2.5, ys[-1], name, fontsize=6.6, color=INK, va="center")
    b11, w11 = rtl[("base", "11")]["total_cycles"], rtl[("w95_ft", "11")]["total_cycles"]
    a.annotate(f"−{num(100 * (1 - w11 / b11), 1)} %", xy=(zeros[-1], w11 / 1000), xytext=(zeros[-1] - 26, 690),
               fontsize=6.6, color=INK, arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.7))
    a.set_xlim(0, 118)
    a.set_ylim(650, 960)
    a.set_xticks([0, 25, 50, 75, 100])
    a.set_xlabel("% weight bằng 0 (model đã huấn luyện lại)", fontsize=7, color=INK_2)
    a.set_ylabel("nghìn chu kỳ / ảnh", fontsize=7, color=INK_2)
    style_axes(a)
    rows = [("2,6 % weight = 0", rtl[("base", "11")]), ("95 % weight = 0", rtl[("w95_ft", "11")])]
    for k, (label, prof) in enumerate(rows):
        ph = prof["phases"]
        comp = ph["compute"]["cycles"] if "compute" in ph else 0
        lw_ = ph["load_wght"]["cycles"]
        rest = prof["total_cycles"] - comp - lw_
        left = 0
        for v, c, txt in ((comp, "#7d7d7d", "tính"), (lw_, S2, "nạp\nweight"), (rest, T_GRAY, "khác")):
            b.barh(k, v / 1000, left=left / 1000, height=0.55, color=c, edgecolor=SURFACE, linewidth=2)
            inside = v > 120000
            b.text((left + v / 2) / 1000 if inside else (left + v) / 1000 + 12, k, f"{txt}\n{fmt(v / 1000)}k",
                   ha="center" if inside else "left", va="center", fontsize=5.8, color=SURFACE if inside else INK)
            left += v
    b.set_ylim(1.75, -0.45)
    b.set_yticks([0, 1])
    b.set_yticklabels([r[0] for r in rows], fontsize=6.8, color=INK)
    b.set_xlabel("nghìn chu kỳ, chế độ (1,1)", fontsize=7, color=INK_2)
    style_axes(b, "x")
    save(fig, path)


def grid_panel(ax, x0, y0, mask, title, cw=0.2, ch=0.17):
    """A 16 x 12 mask (rows = filter positions j, columns = activation positions) and the words of each column."""
    for j in range(16):
        for p in range(12):
            ax.add_patch(Rectangle((x0 + p * cw, y0 + (15 - j) * ch), cw, ch, fc=S1 if mask[j][p] else ZERO_CELL,
                                   ec=AXIS, lw=0.4))
    ws = [words_of([mask[j][p] for j in range(16)]) for p in range(12)]
    for p, w in enumerate(ws):
        ax.text(x0 + p * cw + cw / 2, y0 - 0.18, str(w), ha="center", va="top", fontsize=5.6,
                color=INK if w <= 4 else S2, fontweight="bold" if w > 4 else "normal")
    ax.text(x0 - 0.08, y0 - 0.27, "word:", ha="right", va="center", fontsize=5.4, color=INK_2)
    ax.text(x0 + 6 * cw, y0 + 16 * ch + 0.12, title, ha="center", va="bottom", fontsize=6.6, color=INK,
            linespacing=1.25)
    ax.text(x0 + 6 * cw, y0 - 0.62, f"khối PE = {sum(ws)} word (cột dày nhất: {max(ws)})", ha="center", va="top",
            fontsize=6.2, color=INK)
    return ws


def fig_kinds(path):
    """Three sparsity patterns of the same density (50 %) on one PE's weights, and what each costs the PE block."""
    rng = random.Random(11)
    unst = [[0] * 12 for _ in range(16)]
    cells = [(j, p) for j in range(16) for p in range(12)]
    for j, p in rng.sample(cells, 96):
        unst[j][p] = 1
    cdim = [[0] * 12 for _ in range(16)]
    for j in range(16):
        for g in range(3):                          # 4 channels at one kx: positions kx*4 .. kx*4+3
            for c in rng.sample(range(4), 2):
                cdim[j][g * 4 + c] = 1
    fdim = [[0] * 12 for _ in range(16)]
    for p in range(12):
        fdim[15][p] = 1
        for j in rng.sample(range(15), 7):
            fdim[j][p] = 1
    fig, ax = canvas(7.6, 3.5, 15.0, 4.6)
    grid_panel(ax, 0.6, 1.1, unst, "Không cấu trúc\n(50 % bất kỳ)")
    grid_panel(ax, 5.6, 1.1, cdim, "N:M dọc chiều kênh C\n(2:4 kiểu NVIDIA)")
    grid_panel(ax, 10.6, 1.1, fdim, "N:M0 dọc chiều filter (đề xuất)\n≤ 8 mỗi cột, giữ vị trí cuối")
    ax.text(0.6, 0.12, "Cùng 96 / 192 weight khác 0 (ô xanh). Số dưới mỗi cột: word mà bộ mã hoá CSC của repo cần "
            "(cam đậm: hơn 4). Khối dense = 96 word.", fontsize=6.2, color=INK_2, va="center")
    save(fig, path)


def cells_row(ax, x0, y, col, cw=0.34, ch=0.42):
    for j, v in enumerate(col):
        last = j == len(col) - 1
        ax.add_patch(Rectangle((x0 + j * cw, y), cw, ch, fc=S1 if v else ZERO_CELL, ec=INK if last else AXIS,
                               lw=1.3 if last else 0.5))
        ax.text(x0 + j * cw + cw / 2, y + ch / 2, str(v) if v else "", ha="center", va="center", fontsize=5.4,
                color=SURFACE)


def fig_rule(path, ex):
    """Four example columns: the cells, the encoder's entries grouped in words, and the verdict."""
    fig, ax = canvas(7.6, 3.7, 16.0, 7.6)
    box(ax, 0.1, 6.45, 15.8, 1.05, "Quy tắc:  (số weight khác 0 trong cột) + (1 nếu vị trí cuối bằng 0) ≤ 2W"
        "   ⇔   cột vừa đúng W word\n(W = 4: khối 50 %;  W = 2: khối 25 %;  M0 ≤ 16)", T_ORANGE, size=6.8, bold=True)
    rows = [("a", "2:4, nhóm cuối không giữ vị trí 15: số 0 ở đuôi;\nbộ mã hoá tách một khoảng trống (ô 0,1), 9 ô"),
            ("b", "2:4, giữ vị trí cuối:\n8 ô"),
            ("c", "7 giá trị, vị trí cuối = 0:\nô kết thúc (0, 2), 8 ô"),
            ("d", "9 giá trị:\nvượt giới hạn")]
    ax.text(0.15, 6.15, "cột (16 vị trí, vị trí cuối viền đậm)", fontsize=6.2, color=INK_2, va="center")
    ax.text(6.1, 6.15, "các word mà bộ mã hoá của repo sinh ra (mỗi word 2 ô)", fontsize=6.2, color=INK_2,
            va="center")
    for k, (key, note) in enumerate(rows):
        y = 5.0 - k * 1.45
        e = ex[key]
        cells_row(ax, 0.15, y + 0.2, e["column"])
        ax.text(0.15, y - 0.1, note, fontsize=5.9, color=INK, va="top", linespacing=1.2)
        for w in range(0, len(e["entries"]), 2):
            pair = e["entries"][w:w + 2]
            box(ax, 6.1 + (w // 2) * 1.45, y + 0.12, 1.33, 0.58, " ".join(f"{v},{o}" for v, o in pair),
                T_BLUE if e["words"] <= 4 else T_ORANGE, size=6.0)
        ok = e["words"] <= 4
        ax.text(14.75, y + 0.41, f"{e['words']} word  {'✓' if ok else '✗'}", fontsize=7.4, color=INK,
                fontweight="bold", va="center", ha="center")
        ax.text(14.75, y + 0.0, f"chi phí {e['cost']}", fontsize=6.0, color=INK_2, va="center", ha="center")
    save(fig, path)


def fig_groups(path):
    """Which filters share a PE column, for K = 1, 2, 4 (64 filters, M0 = 16): f = pass*M0*K + j*K + o."""
    fig, axes = new_figure(7.6, 2.5, 1, 3, gridspec_kw={"wspace": 0.32})
    for ax, K, title in zip(axes, (1, 2, 4), ("K = 1 (layer 32×32, 16×16)", "K = 2 (layer 8×8)",
                                                      "K = 4 (layer 4×4, 2×2)")):
        ax.set_xlim(0, 16)
        ax.set_ylim(0.5, 4.9)
        ax.axis("off")
        groups = {}
        for f in range(64):
            p, r = divmod(f, 16 * K)
            j, o = divmod(r, K)
            groups.setdefault((p, o), [None] * 16)[j] = f
        for g, key in enumerate(sorted(groups)):
            y = 3.6 - g * 1.0
            for j, f in enumerate(groups[key]):
                last = j == 15
                ax.add_patch(Rectangle((j, y), 1, 0.85, fc=S1 if last else T_GRAY, ec=SURFACE, lw=1.0))
                ax.text(j + 0.5, y + 0.42, str(f), ha="center", va="center", fontsize=4.9,
                        color=SURFACE if last else INK)
            ax.text(-0.2, y + 0.42, f"nhóm {g}", ha="right", va="center", fontsize=5.6, color=INK_2)
        ax.text(8, 4.75, title, ha="center", va="center", fontsize=7, color=INK)
    fig.subplots_adjust(bottom=0.14)
    fig.text(0.5, 0.02, "Mỗi hàng: các filter của một nhóm cột (lượt p, o), theo vị trí j = 0 … 15. Ô xanh: vị trí "
             "cuối (filter được giữ ở mọi cột).", ha="center", fontsize=6.4, color=INK_2)
    save(fig, path)


def fig_projection(path):
    """The projection algorithm as a flow, and one column worked through."""
    fig, ax = canvas(7.6, 3.9, 15.6, 8.0)
    steps = [("Weight float đã huấn luyện (w)", T_GRAY),
             ("Nhóm cột theo bản dựng: (K, M0) từ mapper\nf = lượt·M0·K + j·K + o", T_BLUE),
             ("Mỗi cột: giữ vị trí cuối\n+ (2W − 1) giá trị |w| lớn nhất còn lại", T_ORANGE),
             ("Mặt nạ M;  w ← w ⊙ M", T_BLUE),
             ("Lượng tử int8 (số 0 sinh thêm\nkhông phá quy tắc)", T_GRAY),
             ("Bộ mã hoá CSC: mỗi cột ≤ W word\nkhối = 12 · W word (used_wght_per_PE)", T_AQUA)]
    for k, (text, fc) in enumerate(steps):
        y = 7.0 - k * 1.25
        box(ax, 0.2, y, 6.4, 0.95, text, fc, size=6.5)
        if k:
            arrow(ax, 3.4, y + 1.25, 3.4, y + 0.95)
    rng = random.Random(5)
    vals = [round(rng.uniform(0.05, 1.0), 2) for _ in range(16)]
    vals[15] = 0.12
    order = sorted(range(15), key=lambda j: -vals[j])[:7]
    keep = set(order) | {15}
    bx, by, bw = 8.0, 1.3, 0.44
    top = max(vals)
    for j, v in enumerate(vals):
        h = 4.6 * v / top
        ax.add_patch(Rectangle((bx + j * bw, by), bw * 0.8, h, fc=S1 if j in keep else T_GRAY, ec="none"))
        ax.text(bx + j * bw + bw * 0.4, by - 0.15, str(j), ha="center", va="top", fontsize=5.4, color=INK_2)
    ax.text(bx + 15 * bw + bw * 0.4, by + 4.6 * vals[15] / top + 0.75, "vị trí cuối:\nluôn giữ", ha="center",
            va="bottom", fontsize=6.0, color=INK)
    arrow(ax, bx + 15 * bw + bw * 0.4, by + 4.6 * vals[15] / top + 0.7, bx + 15 * bw + bw * 0.4,
          by + 4.6 * vals[15] / top + 0.1)
    ax.text(bx, 6.85, "Một cột, W = 4 (≤ 8 ô): |w| theo vị trí j", fontsize=6.6, color=INK, va="center")
    ax.text(bx, 6.35, "xanh = giữ (vị trí cuối + 7 lớn nhất), xám = về 0", fontsize=6.0, color=INK_2, va="center")
    ax.text(bx + 7 * bw, by - 0.75, "vị trí j trong cột", ha="center", va="top", fontsize=6.0, color=INK_2)
    save(fig, path)


def fig_training(path):
    """Two ways to train under the rule: fixed mask after a projection, or SR-STE (mask recomputed every step)."""
    fig, ax = canvas(7.6, 3.6, 15.6, 7.4)
    ax.text(3.7, 7.05, "A. Chiếu một lần, huấn luyện lại với mặt nạ cố định", ha="center", fontsize=7, color=INK,
            fontweight="bold")
    box(ax, 0.6, 5.7, 6.2, 0.8, "Model dense → chiếu theo\nquy tắc → mặt nạ M cố định", T_GRAY, size=6.3)
    box(ax, 0.6, 4.3, 2.8, 0.8, "Lan truyền xuôi\nvới w ⊙ M", T_BLUE, size=6.3)
    box(ax, 4.0, 4.3, 2.8, 0.8, "Hàm mất mát,\nlan truyền ngược", T_BLUE, size=6.3)
    box(ax, 4.0, 2.9, 2.8, 0.8, "Cập nhật w\n(SGD)", T_BLUE, size=6.3)
    box(ax, 0.6, 2.9, 2.8, 0.8, "Áp lại mặt nạ\nw ← w ⊙ M", T_ORANGE, size=6.3)
    arrow(ax, 3.7, 5.7, 2.0, 5.1)
    arrow(ax, 3.4, 4.7, 4.0, 4.7)
    arrow(ax, 5.4, 4.3, 5.4, 3.7)
    arrow(ax, 4.0, 3.3, 3.4, 3.3)
    arrow(ax, 2.0, 3.7, 2.0, 4.3)
    ax.text(0.6, 2.35, "Đã có trong models/train_cifar.py (--prune: mặt nạ theo độ lớn,\náp lại sau mỗi bước); chỉ "
            "cần thay cách chọn mặt nạ.\nHợp cho 50 %: bản không cấu trúc 50 % đã hồi phục\nđủ độ chính xác "
            "(84,91 → 90,57 %).", fontsize=6.0, color=INK, va="top", linespacing=1.3)
    ax.plot([7.75, 7.75], [0.3, 7.2], color=AXIS, lw=0.8)
    ax.text(11.7, 7.05, "B. SR-STE: mặt nạ tính lại ở mỗi bước", ha="center", fontsize=7, color=INK,
            fontweight="bold")
    box(ax, 8.6, 5.7, 6.2, 0.8, "Giữ w dense; mỗi bước:\nM = chiếu(w) theo quy tắc cột", T_GRAY, size=6.3)
    box(ax, 8.6, 4.3, 2.8, 0.8, "Lan truyền xuôi\nvới w̃ = w ⊙ M", T_BLUE, size=6.3)
    box(ax, 12.0, 4.3, 2.8, 0.8, "Gradient g theo w̃\n(qua thẳng về w)", T_BLUE, size=6.3)
    box(ax, 12.0, 2.9, 2.8, 0.8, "w ← w − η [ g\n+ λ (1 − M) ⊙ w ]", T_ORANGE, size=6.3)
    box(ax, 8.6, 2.9, 2.8, 0.8, "Mặt nạ có thể đổi\nở bước sau", T_BLUE, size=6.3)
    arrow(ax, 11.7, 5.7, 10.0, 5.1)
    arrow(ax, 11.4, 4.7, 12.0, 4.7)
    arrow(ax, 13.4, 4.3, 13.4, 3.7)
    arrow(ax, 12.0, 3.3, 11.4, 3.3)
    arrow(ax, 10.0, 3.7, 10.0, 4.3)
    ax.text(8.6, 2.35, "Weight bị cắt vẫn nhận gradient nên có thể quay lại;\nsố hạng λ (1 − M) ⊙ w kéo dần chúng về "
            "0\n(Zhou et al., ICLR 2021). Dành cho 25 %, nơi cắt\nmột lần mất nhiều hơn.", fontsize=6.0, color=INK,
            va="top", linespacing=1.3)
    save(fig, path)


def fig_relabel(path):
    """Relabelling filters: build A's column i, position j -> build B's column i, position j."""
    fig, ax = canvas(7.6, 4.0, 15.6, 8.6)
    a_cols = [[0, 1, 2, 3], [4, 5, 6, 7]]          # K = 1, M0 = 4 (illustration)
    b_cols = [[0, 2, 4, 6], [1, 3, 5, 7]]          # K = 2
    slot = {a_cols[i][j]: b_cols[i][j] for i in range(2) for j in range(4)}
    tint = [T_BLUE, T_ORANGE]
    x0, step = 1.4, 1.05
    ax.text(x0 - 0.2, 7.95, "Bản dựng A (K = 1): cột 0 = vị trí 0 1 2 3, cột 1 = vị trí 4 5 6 7", fontsize=6.5,
            color=INK, va="center")
    ax.text(x0 - 0.2, 3.9, "Bản dựng B (K = 2): cột 0 = vị trí 0 2 4 6, cột 1 = vị trí 1 3 5 7", fontsize=6.5,
            color=INK, va="center")
    for f in range(8):
        i = 0 if f < 4 else 1
        box(ax, x0 + f * step, 6.75, 0.85, 0.7, f"w{f}", tint[i], size=6.3)
        box(ax, x0 + slot[f] * step, 4.6, 0.85, 0.7, f"w{f}", tint[i], size=6.3)
        arrow(ax, x0 + f * step + 0.42, 6.72, x0 + slot[f] * step + 0.42, 5.33, color=MUTED)
        ax.text(x0 + f * step + 0.42, 7.55, str(f), ha="center", va="center", fontsize=5.6, color=INK_2)
        ax.text(x0 + f * step + 0.42, 4.47, str(f), ha="center", va="top", fontsize=5.6, color=INK_2)
    ax.text(x0 - 0.35, 7.1, "filter", ha="right", va="center", fontsize=6.0, color=INK_2)
    ax.text(x0 - 0.35, 4.95, "filter", ha="right", va="center", fontsize=6.0, color=INK_2)
    ax.text(x0 - 0.35, 7.55, "vị trí", ha="right", va="center", fontsize=5.6, color=INK_2)
    ax.text(x0 - 0.35, 4.3, "vị trí", ha="right", va="center", fontsize=5.6, color=INK_2)
    ax.text(10.2, 6.05, "đổi nhãn π:\nfilter ở cột i, vị trí j của A\n→ cột i, vị trí j của B\n\nxanh: cột 0, cam: cột 1;"
            "\nmỗi cột giữ nguyên tập\nweight và thứ tự", fontsize=6.3, color=INK, va="center", linespacing=1.3)
    items = ["bias, scale / shift BatchNorm (đã gộp)", "ngưỡng activation theo kênh", "scale lượng tử theo kênh",
             "kênh vào của layer sau (không ảnh", "   hưởng quy tắc của layer đó)", "thứ tự flatten trước Dense"]
    box(ax, 0.3, 0.2, 7.3, 3.3, "", T_PE)
    ax.text(0.5, 3.12, "Đi theo π (để mạng giữ nguyên về số học):", fontsize=6.5, color=INK, fontweight="bold",
            va="center")
    for k, t in enumerate(items):
        ax.text(0.7, 2.65 - k * 0.44, ("• " if not t.startswith(" ") else "  ") + t.strip(), fontsize=6.2, color=INK,
                va="center")
    box(ax, 8.0, 0.2, 7.4, 3.3, "", T_PE)
    ax.text(8.2, 3.12, "Hai việc của cùng một phép đổi nhãn:", fontsize=6.5, color=INK, fontweight="bold",
            va="center")
    for k, t in enumerate(["1. chuyển một mặt nạ sang bản dựng khác", "    có cùng M0 (đo: 0 % cột vi phạm ở",
                           "    mọi layer cùng M0)", "2. chọn filter nằm ở vị trí cuối (filter",
                           "    được giữ ở mọi cột): nên là filter", "    quan trọng nhất"]):
        ax.text(8.4, 2.65 - k * 0.44, t, fontsize=6.2, color=INK, va="center")
    save(fig, path)


def fig_nested(path, l1):
    """Nested blocks for builds with a smaller M0, and the L1 share of the weights each rule keeps."""
    fig, (a, b) = new_figure(7.6, 2.9, 1, 2, gridspec_kw={"width_ratios": [1.0, 1.15]})
    a.set_xlim(-0.3, 16.6)
    a.set_ylim(0, 6.2)
    a.axis("off")
    for row, (sub, label) in enumerate(((16, "M0 = 16: ≤ 8 trong 16"), (8, "M0 = 8: ≤ 4 mỗi nửa"),
                                        (4, "M0 = 4: ≤ 2 mỗi phần tư"))):
        y = 4.6 - row * 1.9
        for j in range(16):
            blk = j // sub
            a.add_patch(Rectangle((j, y), 1, 0.8, fc=T_BLUE if blk % 2 == 0 else T_AQUA, ec=SURFACE, lw=1.0))
            if j % sub == sub - 1:
                a.add_patch(Rectangle((j, y), 1, 0.8, fc="none", ec=INK, lw=1.2))
        a.text(0, y + 1.05, label, fontsize=6.4, color=INK, va="center")
    a.text(0, 0.25, "viền đậm: vị trí cuối của mỗi khối. Chi phí cộng dồn được:\nmỗi khối con thoả → cả cột thoả.",
           fontsize=6.0, color=INK_2, va="center")
    cats = ["không cấu trúc", "khối 16", "lồng tới 8", "lồng tới 4"]
    keys = ["unstructured", "block16", "block8", "block4"]
    xs = range(len(cats))
    for k, (row, c, name) in enumerate(((l1[0], S1, "50 % giữ lại"), (l1[1], S2, "25 % giữ lại"))):
        vals = [100 * row[key] for key in keys]
        bx = [x + (k - 0.5) * 0.36 for x in xs]
        b.bar(bx, vals, width=0.34, color=c, edgecolor=SURFACE, linewidth=1.2, label=name)
        for x, v in zip(bx, vals):
            b.text(x, v + 1.5, num(v, 1), ha="center", fontsize=5.8, color=INK)
    b.set_xticks(list(xs))
    b.set_xticklabels(cats, fontsize=6.6, color=INK)
    b.set_ylabel("% tổng |w| được giữ (model dense)", fontsize=6.8, color=INK_2)
    b.set_ylim(0, 100)
    b.legend(frameon=False, fontsize=6.4, loc="upper right")
    style_axes(b)
    save(fig, path)


def fig_portability(path, port):
    """Longest PE block / dense block when a mask made for the base build runs on another build, without relabelling."""
    fig, ax = new_figure(7.2, 2.6)
    names = [p["config"].replace(" (gốc)", "\n(gốc)") for p in port]
    vals = [100 * p["block_words"] / p["dense_words"] for p in port]
    ax.bar(range(len(port)), vals, width=0.55, color=S1, edgecolor=SURFACE)
    for k, (p, v) in enumerate(zip(port, vals)):
        ax.text(k, v + 2, f"{num(v, 0)} %", ha="center", fontsize=6.6, color=INK)
        ax.text(k, 6, f"{pct(p['violating_plain'], 0)} cột\nvi phạm", ha="center", fontsize=5.8, color=SURFACE)
    ax.axhline(50, color=INK_2, ls="--", lw=0.9)
    ax.text(-0.4, 96, "đường gạch: mặt nạ khớp bản dựng (sau đổi nhãn) = 50 %", ha="left", fontsize=6.4,
            color=INK)
    ax.set_xticks(range(len(port)))
    ax.set_xticklabels(names, fontsize=6.4, color=INK)
    ax.set_ylabel("khối dài nhất / khối dense (%)", fontsize=6.8, color=INK_2)
    ax.set_ylim(0, 102)
    style_axes(ax)
    save(fig, path)


def fig_optc(path, ub):
    """Longest PE block under option C (measured): unstructured checkpoints vs the column rule."""
    fig, ax = new_figure(6.6, 2.7)
    xs = [100 * r["zeros"] for r in ub]
    ys = [100 * r["block_words"] / r["dense_words"] for r in ub]
    ax.plot([0, 100], [100, 0], color=MUTED, lw=0.9, ls="--")
    ax.text(24, 66, "khối tỉ lệ đúng với số weight khác 0", fontsize=6.0, color=INK_2, rotation=-21, ha="center",
            va="center")
    ax.plot(xs, ys, color=S1, lw=2, marker="o", ms=4.5, markeredgecolor=SURFACE, markeredgewidth=1, zorder=3)
    names = {"base": "gốc", "w50_ft": "w50", "w70_ft": "w70", "w80_ft": "w80", "w90_ft": "w90"}
    for r, x, y in zip(ub, xs, ys):
        ax.text(x + 1.5, y + 3, f"{names.get(r['checkpoint'], r['checkpoint'])}: {num(y, 0)} %", fontsize=6.2,
                color=INK)
    ax.scatter([50, 75], [50, 25], s=34, color=S2, edgecolor=SURFACE, linewidth=1, zorder=4)
    for x, y in ((50, 50), (75, 25)):
        ax.text(x - 1.5, y - 4, f"quy tắc {100 - x} %: {y} %", fontsize=6.2, color=INK, ha="right", va="top")
    ax.text(3, 8, "xanh: checkpoint không cấu trúc đã có (đo);  cam: quy tắc cột (theo cấu tạo)", fontsize=6.0,
            color=INK_2)
    ax.set_xlim(-2, 100)
    ax.set_ylim(0, 108)
    ax.set_xlabel("% weight bằng 0", fontsize=6.8, color=INK_2)
    ax.set_ylabel("khối dài nhất / khối dense (%)", fontsize=6.8, color=INK_2)
    style_axes(ax)
    save(fig, path)


def fig_block(path, dma):
    """Words of one PE block per pass (12 columns) and DMA words of one pass-block, per format."""
    fig, (a, b) = new_figure(7.6, 2.5, 1, 2, gridspec_kw={"width_ratios": [1.1, 1], "wspace": 0.75})
    a.set_xlim(-6.5, 112)
    a.set_ylim(-0.6, 3.2)
    a.axis("off")
    for row, (label, wpc) in enumerate((("dense / CSC hôm nay", 8), ("quy tắc 50 %", 4), ("quy tắc 25 %", 2))):
        y = 2.3 - row * 1.1
        for c in range(12):
            a.add_patch(Rectangle((c * wpc, y), wpc, 0.6, fc=T_BLUE if c % 2 == 0 else T_AQUA, ec=SURFACE, lw=0.8))
        a.text(-1, y + 0.3, label, ha="right", va="center", fontsize=6.4, color=INK)
        a.text(12 * wpc + 1.5, y + 0.3, f"{12 * wpc} word", va="center", fontsize=6.4, color=INK)
    a.text(0, -0.35, "mỗi ô màu = 1 cột (8 / 4 / 2 word)", fontsize=6.0, color=INK_2)
    labels = [d[0] for d in dma]
    vals = [d[1] for d in dma]
    b.barh(range(len(dma)), vals, height=0.55, color=S1, edgecolor=SURFACE)
    for k, v in enumerate(vals):
        b.text(v + 8, k, f"{v}", va="center", fontsize=6.6, color=INK)
    b.set_yticks(range(len(dma)))
    b.set_yticklabels(labels, fontsize=6.4, color=INK)
    b.invert_yaxis()
    b.set_xlim(0, 560)
    b.set_xlabel("word DMA 64 bit cho khối của một lượt", fontsize=6.8, color=INK_2)
    style_axes(b, "x")
    save(fig, path)


def scenario_rows():
    """Per-pass model (estimate) for an L3-like pass: W = 96 f + 2, MAC = 88 f, other = 19, psum read 16, iact 72."""
    n, total, w0, i0, mac0, psum = PASSES["L3"]
    other = total - w0 - mac0
    rows = []
    for f, tag in ((1.0, "dense"), (0.5, "50 %"), (0.25, "25 %")):
        w, mac = 96 * f + 2, mac0 * f
        send = max(w, i0)
        rows.append(("Hôm nay (chỉ Python)", tag, [("W", 0, w), ("I", 0, i0), ("MAC", send, send + mac),
                                                   ("other", send + mac, send + mac + other)], send + mac + other))
    for f, tag in ((1.0, "dense"), (0.5, "50 %"), (0.25, "25 %")):
        w, mac = 96 * f + 2, mac0 * f
        t = w + mac + other
        tot = max(t, i0)
        segs = [("W", 0, w), ("MAC", w, w + mac), ("other", w + mac, t)]
        if tot > t:
            segs.append(("wait", t, tot))
        segs.append(("Ihid", tot - i0, tot))
        rows.append(("+ đệm đôi SPad iact", tag, segs, tot))
    for f, tag in ((1.0, "dense"), (0.5, "50 %"), (0.25, "25 %")):
        mac = mac0 * f
        t = mac + other + psum
        tot = max(t, i0)
        segs = [("MAC", 0, mac), ("other", mac, mac + other), ("psum", mac + other, t)]
        if tot > t:
            segs.append(("wait", t, tot))
        segs.append(("Ihid", tot - i0, tot))
        rows.append(("+ giữ weight trong PE", tag, segs, tot))
    return rows


def fig_scenarios(path, rows):
    colors = {"W": S1, "I": S2, "MAC": S3, "other": T_GRAY, "psum": "#bdbdbd", "wait": SURFACE}
    fig, ax = new_figure(7.6, 3.9)
    ys = []
    y = 0
    prev = None
    for group, tag, segs, tot in rows:
        if prev is not None and group != prev:
            y += 0.55
        prev = group
        ys.append(y)
        for kind, x0, x1 in segs:
            if kind in ("W", "I") and any(s[0] == "I" for s in segs):
                yy, hh = (y - 0.17, 0.32) if kind == "W" else (y + 0.17, 0.32)
            elif kind == "Ihid":
                ax.add_patch(Rectangle((x0, y + 0.33), x1 - x0, 0.12, fc=S2, ec="none", alpha=0.45))
                continue
            else:
                yy, hh = y, 0.62
            ax.barh(yy, x1 - x0, left=x0, height=hh, color=colors[kind], edgecolor=SURFACE if kind != "wait"
                    else MUTED, linewidth=0.8, hatch="////" if kind == "wait" else None)
        ax.text(tot + 4, y, f"{fmt(tot)}", va="center", fontsize=6.8, color=INK, fontweight="bold")
        y += 1
    ax.set_yticks(ys)
    ax.set_yticklabels([f"{g}: {t}" for g, t, _s, _x in rows], fontsize=6.4, color=INK)
    ax.invert_yaxis()
    ax.set_xlim(0, 240)
    ax.set_xlabel("chu kỳ mỗi lượt (ước lượng cho lượt kiểu L3; dense hôm nay = 205, đo)", fontsize=6.8,
                  color=INK_2)
    handles = [Rectangle((0, 0), 1, 1, fc=S1), Rectangle((0, 0), 1, 1, fc=S2), Rectangle((0, 0), 1, 1, fc=S3),
               Rectangle((0, 0), 1, 1, fc=T_GRAY), Rectangle((0, 0), 1, 1, fc="#bdbdbd"),
               Rectangle((0, 0), 1, 1, fc=S2, alpha=0.45), Rectangle((0, 0), 1, 1, fc=SURFACE, ec=MUTED, hatch="////")]
    ax.legend(handles, ["gửi weight", "gửi iact", "MAC", "khởi động / kết thúc lượt", "đọc psum lộ ra",
                        "gửi iact lượt sau (chồng)", "chờ iact"], frameon=False, fontsize=5.9, ncol=4,
              loc="upper center", bbox_to_anchor=(0.45, -0.17))
    style_axes(ax, "x")
    save(fig, path)


def fig_capacity(path, cap):
    """Weight words one PE must hold to keep a whole layer's weights, per conv layer and density (log scale)."""
    fig, ax = new_figure(7.6, 2.9)
    xs = list(range(len(cap)))
    for key, c, name, dx in (("words_dense", S1, "dense", -0.18), ("words_50", S2, "quy tắc 50 %", 0.0),
                             ("words_25", S3, "quy tắc 25 %", 0.18)):
        ax.scatter([x + dx for x in xs], [r[key] for r in cap], s=22, color=c, edgecolor=SURFACE, linewidth=0.8,
                   zorder=3, label=name)
    for yv, label in ((256, "SPad hôm nay: 256 word"), (512, "≈ 1 RAMB18 (≈ 512 word 24 bit)"),
                      (1024, "≈ 2 RAMB18")):
        ax.axhline(yv, color=INK_2, ls="--", lw=0.7)
        ax.text(len(cap) - 0.4, yv * 1.08, label, ha="right", fontsize=5.9, color=INK_2)
    total = sum(r["compute_cycles"] for r in cap)
    ax.set_xticks(xs)
    ax.set_xticklabels([f"L{HW_LAYER[r['conv']]}\n{num(100 * r['compute_cycles'] / total, 0)} %" for r in cap],
                       fontsize=6.0, color=INK)
    ax.set_yscale("log")
    ax.set_yticks([32, 64, 128, 256, 512, 1024, 2048, 4096, 8192])
    ax.set_yticklabels(["32", "64", "128", "256", "512", "1024", "2048", "4096", "8192"], fontsize=6.2)
    ax.set_ylim(30, 9000)
    ax.set_ylabel("word 24 bit mỗi PE (cả layer)", fontsize=6.8, color=INK_2)
    ax.legend(frameon=False, fontsize=6.4, loc="lower left", ncol=3, bbox_to_anchor=(0.0, 1.0))
    ax.text(-0.6, 13, "dưới tên layer: tỉ trọng của layer trong phần tính", fontsize=5.8, color=INK_2)
    style_axes(ax)
    save(fig, path)


def fig_roadmap(path):
    fig, ax = canvas(7.6, 3.4, 16.0, 7.0)
    steps = [("P0 · Python", "Mặt nạ theo cột\n(50 / 25 %), đổi nhãn\nfilter, huấn luyện lại;\nđộ chính xác int8\n"
              "(10.000 ảnh)", T_BLUE),
             ("P1 · mô phỏng RTL", "Khối = khối mã hoá\ndài nhất (phương án C);\nRTL khớp từng bit,\nđo chu kỳ",
              T_BLUE),
             ("P2 · RTL", "Đệm đôi SPad iact:\ngửi iact lượt sau\ntrong lúc nhân", T_ORANGE),
             ("P3 · RTL", "Giữ weight trong PE\ncho layer vừa\ndung lượng (25 %,\n1–2 RAMB18)", T_ORANGE),
             ("P4 · RTL (tuỳ)", "Activation 8 bit trên\nđường tới PE, nếu\n72 chu kỳ bị chặn\nbởi độ rộng bus",
              T_GRAY)]
    for k, (title, text, fc) in enumerate(steps):
        x = 0.1 + k * 3.2
        box(ax, x, 3.1, 2.75, 0.75, title, fc, size=6.4, bold=True)
        box(ax, x, 0.9, 2.75, 2.05, text, T_PE, size=5.9)
        if k:
            arrow(ax, x - 0.45, 3.47, x, 3.47)
    gx = 0.1 + 2 * 3.2 - 0.25
    ax.add_patch(Polygon([[gx, 4.35], [gx + 0.35, 4.8], [gx, 5.25], [gx - 0.35, 4.8]], closed=True, fc=T_ORANGE,
                         ec=INK_2, lw=0.8))
    ax.text(gx, 5.55, "cổng: RTL khớp từng bit khi khối ngắn hơn dense", ha="center", fontsize=6.4, color=INK)
    arrow(ax, gx, 4.35, gx, 3.9)
    ax.text(0.1, 6.55, "Không sửa RTL", fontsize=6.8, color=INK, fontweight="bold")
    ax.plot([0.1, 6.15], [6.3, 6.3], color=S1, lw=2)
    ax.text(6.5, 6.55, "Sửa RTL (cần duyệt từng bước)", fontsize=6.8, color=INK, fontweight="bold")
    ax.plot([6.5, 15.8], [6.3, 6.3], color=S2, lw=2)
    ax.text(0.1, 0.35, "Đích: sàn của một lượt là gửi iact (72 chu kỳ ở nền MNIST); P2 + P3 tiến tới sàn đó.",
            fontsize=6.3, color=INK_2)
    save(fig, path)


# ====================================================================================== data
def sweep():
    rtl = {}
    for n in ("base", "w50_ft", "w70_ft", "w90_ft", "w95_ft"):
        for m in ("11", "10"):
            rtl[(n, m)] = load(os.path.join(SWEEP, "rtl", f"{n}_{m}.json"))
        e = load(os.path.join(SWEEP, "eval", f"{n}.json"))
        rtl[("z", n)] = 100.0 * e["weight_zero_fraction"]
        rtl[("acc", n)] = e["accuracy"]["hardware_exact_psum"]
    for n in ("w50_os",):
        e = load(os.path.join(SWEEP, "eval", f"{n}.json"))
        rtl[("acc", n)] = e["accuracy"]["hardware_exact_psum"]
    return rtl


DMA_ROWS = [("(1,1) CSC hôm nay", 96 * 5), ("(1,0) dense 8 bit", 96 * 3), ("(1,1) + quy tắc 50 %", 48 * 5),
            ("(1,1) + quy tắc 25 %", 24 * 5)]


def network_estimate(an):
    """Rough network estimate for VGG16-narrow (image 0, mode (1,1)): conv compute scaled by the per-pass ratio of the
    probed layer that resembles it (L3 for L1/L3/L4, L7 for L6-8, L11 for L10-15; L0 kept dense), conv weight loading
    scaled by the block. Returns {density: (cycles, change)}."""
    cap = an["capacity"]
    out = {}
    for f in (0.5, 0.25):
        ratios = {}
        for name in ("L3", "L7", "L11"):
            n, total, w, i, mac, psum = PASSES[name]
            other = total - w - mac
            ratios[name] = (max(96 * f + 2, i) + mac * f + other) / total
        like = {1: "L3", 3: "L3", 4: "L3", 6: "L7", 7: "L7", 8: "L7"}
        saved = 0
        for r in cap:
            hw = HW_LAYER[r["conv"]]
            if hw == 0:
                continue
            saved += r["compute_cycles"] * (1 - ratios[like.get(hw, "L11")])
        conv_load = an["profile_phases"]["load_wght"] - 960 - 2700     # minus L0 (kept dense) and the Dense layer
        saved += conv_load * (1 - f)
        new = an["profile_total"] - saved
        out[f] = (new, new / an["profile_total"] - 1)
    return out


# ====================================================================================== document
def caption(doc, text):
    cap = doc.add_paragraph(text)
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.runs[0].italic = True
    cap.runs[0].font.size = Pt(10)


# Figures and sections are numbered as they are added; text refers to them by key with the tokens ⟦h:key⟧ (figure)
# and ⟦s:key⟧ (section), resolved once the whole document exists (forward references work).
FIG_NO, SEC_NO, COUNT = {}, {}, {"fig": 0, "sec": [0, 0]}
FIG_PATHS = {}


def pic(doc, key, width_cm, text):
    COUNT["fig"] += 1
    FIG_NO[key] = COUNT["fig"]
    doc.add_picture(FIG_PATHS[key], width=Cm(width_cm))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption(doc, f"Hình {COUNT['fig']}. {text}")


def sec(doc, title, level, key):
    n = COUNT["sec"]
    if level == 1:
        n[0], n[1] = n[0] + 1, 0
        number = f"{n[0]}"
    else:
        n[1] += 1
        number = f"{n[0]}.{n[1]}"
    SEC_NO[key] = number
    doc.add_heading(f"{number}. {title}", level=level)


def resolve(doc):
    """Replace the ⟦h:key⟧ / ⟦s:key⟧ tokens in every run of the body and the tables."""
    import re
    def sub(text):
        text = re.sub(r"⟦h:(\w+)⟧", lambda m: f"Hình {FIG_NO[m.group(1)]}", text)
        return re.sub(r"⟦s:(\w+)⟧", lambda m: SEC_NO[m.group(1)], text)
    paragraphs = list(doc.paragraphs) + [p for t in doc.tables for r in t.rows for c in r.cells for p in c.paragraphs]
    for p in paragraphs:
        for r in p.runs:
            if "⟦" in r.text:
                r.text = sub(r.text)
    left = [p.text for p in paragraphs if "⟦" in p.text]
    assert not left, left


def code(doc, lines):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Cm(0.8)
    for k, line in enumerate(lines):
        r = p.add_run(line + ("\n" if k < len(lines) - 1 else ""))
        r.font.name = "Consolas"
        r.element.rPr.rFonts.set(qn("w:eastAsia"), "Consolas")
        r.font.size = Pt(9.5)
    return p


def note(doc, text):
    p = doc.add_paragraph()
    r = p.add_run(text)
    r.italic = True
    r.font.size = Pt(10.5)
    return p


def figures(an, rtl):
    os.makedirs(OUT_DIR, exist_ok=True)
    ex = an["examples"]
    P = {k: os.path.join(OUT_DIR, f"{k}_{TAG}.png") for k in (
        "tong_quan", "truoc_sau", "tich_chap", "muc_thua", "dinh_dang", "dataflow", "lech_tai", "nm_dbb", "chieu_ly", "ste", "hoan_vi", "cau_noi",
        "duong_weight", "mot_luot", "cot_weight", "thua_hom_nay", "ba_kieu", "quy_tac", "nhom_cot", "chieu",
        "huan_luyen", "doi_nhan", "long_nhau", "phuong_an_c", "di_dong", "khoi_dma", "kich_ban", "dung_luong",
        "lo_trinh")}
    fig_overview(P["tong_quan"])
    fig_before_after(P["truoc_sau"])
    for key, fn in (("tich_chap", fig_conv), ("muc_thua", fig_granularity), ("dinh_dang", fig_formats),
                    ("dataflow", fig_dataflow), ("lech_tai", fig_imbalance), ("nm_dbb", fig_nm),
                    ("chieu_ly", fig_prune), ("ste", fig_ste), ("hoan_vi", fig_permute), ("cau_noi", fig_bridge)):
        fn(P[key])
    fig_path(P["duong_weight"])
    fig_pass(P["mot_luot"])
    fig_column(P["cot_weight"], ex)
    fig_sweep(P["thua_hom_nay"], rtl)
    fig_kinds(P["ba_kieu"])
    fig_rule(P["quy_tac"], ex)
    fig_groups(P["nhom_cot"])
    fig_projection(P["chieu"])
    fig_training(P["huan_luyen"])
    fig_relabel(P["doi_nhan"])
    fig_nested(P["long_nhau"], an["l1_kept"])
    fig_optc(P["phuong_an_c"], an["unstructured_blocks"])
    fig_portability(P["di_dong"], an["portability"])
    fig_block(P["khoi_dma"], DMA_ROWS)
    fig_scenarios(P["kich_ban"], scenario_rows())
    fig_capacity(P["dung_luong"], an["capacity"])
    fig_roadmap(P["lo_trinh"])
    return P


def build(only_figures=False):
    an = load(ANALYSIS)
    if an is None:
        sys.exit(f"missing {ANALYSIS}: run doc/experiments/2026-12-17_nm0_proposal/analysis.py first")
    rtl = sweep()
    P = figures(an, rtl)
    FIG_PATHS.update(P)
    if only_figures:
        return
    est = network_estimate(an)
    rows = scenario_rows()
    l1 = {round(r["density"], 2): r for r in an["l1_kept"]}
    viol = {v["checkpoint"]: v for v in an["violations"]}
    port = an["portability"]
    cap = an["capacity"]
    b11, w95 = rtl[("base", "11")]["total_cycles"], rtl[("w95_ft", "11")]["total_cycles"]
    lw_b, lw_w = rtl[("base", "11")]["phases"]["load_wght"]["cycles"], rtl[("w95_ft", "11")]["phases"]["load_wght"][
        "cycles"]
    tot_by = {(g, t): x for g, t, _s, x in rows}
    ub50 = next(r["block_words"] / r["dense_words"] for r in an["unstructured_blocks"] if r["checkpoint"] == "w50_ft")

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Times New Roman"
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    style.font.size = Pt(12)
    for section in doc.sections:
        section.left_margin = section.right_margin = Cm(2.2)
        section.top_margin = section.bottom_margin = Cm(2.0)
    title = doc.add_heading("ĐỀ XUẤT HƯỚNG PHÁT TRIỂN MỚI", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = sub.add_run("Weight thưa có cấu trúc theo cột của PE (N:M0 dọc chiều filter) cho OpenEye:\nđồng thiết kế "
                    "thuật toán và phần cứng")
    r.bold = True
    r.font.size = Pt(14)
    info = doc.add_paragraph()
    info.alignment = WD_ALIGN_PARAGRAPH.CENTER
    info.add_run(f"Người thực hiện: Nguyễn Ngọc Trường Phi\nNgày: {DATE}\nMã nguồn: "
                 "github.com/DevFi-23/OpenEye_Customize (nhánh dev)").font.size = Pt(11)
    note(doc, "Đây là tài liệu đề xuất: chưa sửa RTL hay toolchain. Số đo lấy từ dữ liệu sẵn có của dự án và từ "
              "script doc/experiments/2026-12-17_nm0_proposal/analysis.py (chạy lại được). Mọi con số ước lượng được "
              "ghi rõ là ước lượng.")

    # ------------------------------------------------------------------------------------------- 1
    sec(doc, "Tóm tắt", 1, "tom_tat")
    bullets(doc, [
        f"Vấn đề. Hôm nay weight bằng 0 chỉ giúp được phần nhân. Khối weight của mỗi PE dài cố định (một thanh ghi "
        f"chung cho cả layer), nên lượng DMA và 98 chu kỳ gửi weight mỗi lượt không đổi. Đo trên VGG16-narrow: 95 % "
        f"weight bằng 0 chỉ giảm {num(100 * (1 - w95 / b11), 1)} % chu kỳ; phần nạp weight giữ nguyên "
        f"{fmt(lw_b)} chu kỳ ở mọi mức.",
        "Ý tưởng. Giới hạn số weight khác 0 trong mỗi cột weight của PE (một cột = một vị trí activation × M0 "
        "filter). Cột vừa đúng W word khi: số khác 0 + (1 nếu vị trí cuối bằng 0) ≤ 2W. Khi mọi cột thoả, khối "
        "của PE ngắn lại đúng tỉ lệ: DMA ít hơn, gửi weight nhanh hơn, phần nhân ít hơn, và 48 PE có cùng tải.",
        "Bước đầu không cần sửa RTL: toolchain chỉ cần đặt độ dài khối bằng khối mã hoá dài nhất (phương án C). Cổng "
        "kiểm duy nhất là RTL chạy khớp từng bit khi khối ngắn hơn khối dense; việc này chưa được kiểm. Phương án C "
        f"có ích cả cho model không cấu trúc đã có (đo: w50_ft còn {pct(ub50, 0)} khối), nhưng quy tắc cột đạt "
        "khối 50 % ngay ở 50 % weight bằng 0.",
        f"Ước lượng (chưa đo), lượt kiểu L3: {fmt(tot_by[('Hôm nay (chỉ Python)', 'dense')])} → "
        f"{fmt(tot_by[('Hôm nay (chỉ Python)', '50 %')])} chu kỳ (50 %) / "
        f"{fmt(tot_by[('Hôm nay (chỉ Python)', '25 %')])} chu kỳ (25 %); DMA weight −50 / −75 %. Cả mạng VGG16-narrow "
        f"khoảng {num(100 * est[0.5][1], 0)} % / {num(100 * est[0.25][1], 0)} % chu kỳ (ước lượng thô, mục ⟦s:kich_ban⟧).",
        "Sau đó, sàn của một lượt là gửi activation (72 chu kỳ). Phần RTL chính tiếp theo là đệm đôi SPad iact; giữ "
        "weight trong PE chỉ khả thi ở mức 25 % và/hoặc với 2 RAMB18 mỗi PE.",
        "Đã kiểm: quy tắc khớp chính xác với bộ mã hoá của repo (duyệt hết); lượng tử int8 không phá quy tắc; mặt nạ "
        "chuyển được giữa các bản dựng cùng M0 bằng cách đổi nhãn filter (0 % cột vi phạm); mặt nạ lồng nhau cho "
        "bản dựng có M0 nhỏ hơn.",
        f"Cái giá: quy tắc giữ {pct(l1[0.5]['block16'])} tổng |w| ở mức 50 % (không cấu trúc: "
        f"{pct(l1[0.5]['unstructured'])}), {pct(l1[0.25]['block16'])} ở 25 % (không cấu trúc: "
        f"{pct(l1[0.25]['unstructured'])}). Cần huấn luyện lại; độ chính xác phải đo (bước P0).",
        "Tính mới: N:M dọc chiều filter tự nó không mới (Elsen 2020, Hubara 2021, Chu 2025). Đóng góp đứng vững là "
        "đồng thiết kế với PE row-stationary + CSC của OpenEye và phép đo khớp từng bit trên RTL."])
    para(doc, "Cách đọc: mục ⟦s:tong_quan⟧ là tổng quan đề xuất (bài toán, ý tưởng, luồng xử lý, trạng thái); mục "
              "⟦s:ly_thuyet⟧ trình bày lý thuyết chung (chưa gắn với OpenEye); mục ⟦s:hom_nay⟧ mô tả "
              "OpenEye hôm nay; mục ⟦s:y_tuong⟧ và ⟦s:thuat_toan⟧ là ý tưởng và thuật toán, mỗi phần mở đầu bằng "
              "nguyên lý lấy từ mục ⟦s:ly_thuyet⟧; mục ⟦s:phan_cung⟧ là phần cứng; mục ⟦s:ke_hoach⟧, ⟦s:rui_ro⟧ là kế "
              "hoạch và rủi ro.")

    doc.add_heading("Các khái niệm dùng trong tài liệu", level=2)
    table(doc, ["Khái niệm", "Nghĩa"], [
        ["MAC", "một phép nhân-cộng: psum += weight × activation"],
        ["PE", "phần tử xử lý; nền MNIST có 48 PE (CR 2, CC 2, X 4, Y 3)"],
        ["dataflow", "cách chia và sắp các vòng lặp của tích chập cho phần cứng (mục ⟦s:dataflow⟧)"],
        ["mặt nạ", "tensor 0/1 cùng hình dạng weight; 0 = weight bị cắt"],
        ["N:M", "mỗi nhóm M vị trí liên tiếp có nhiều nhất N giá trị khác 0 (mục ⟦s:nm_dbb⟧)"],
        ["CSC", "nén theo cột: mỗi giá trị khác 0 kèm số số 0 đứng trước nó (mục ⟦s:dinh_dang⟧)"],
        ["lượt", "một lần nạp weight + activation vào PE rồi nhân (needed_wght_cycles lượt mỗi layer)"],
        ["M0", "số filter mỗi PE tính trong một lượt (used_psum_per_PE); 16 ở mọi conv của VGG16-narrow"],
        ["cột", "M0 weight của một vị trí activation (một kênh, một kx); PE đọc cả cột khi activation khác 0"],
        ["ô, word", "ô = (giá trị 8 bit, overhead 4 bit); word 24 bit = 2 ô"],
        ["khối", "số word weight mỗi PE mỗi lượt (used_wght_per_PE); hôm nay 96"],
        ["K", "số kernel tính cùng lúc (different_kernels_per_calculation); quyết định filter nào chung một cột"],
        ["(1,1), (1,0)", "bản dựng: iact thưa + weight CSC; iact thưa + weight dense 8 bit"],
        ["mật độ", "tỉ lệ weight khác 0 (50 % = một nửa weight bằng 0)"],
        ["đo / ước lượng", "đo: mô phỏng RTL hoặc script trên dữ liệu thật; ước lượng: tính từ mô hình, chưa chạy"]],
        widths=[3.2, 13])

    # ------------------------------------------------------------------------------------------- 2 (overview)
    sec(doc, "Tổng quan đề xuất", 1, "tong_quan")
    para(doc, "Mục này cho bức tranh chung trước khi đi vào chi tiết: đề xuất giải bài toán gì, ý tưởng chính, luồng "
              "xử lý từ model tới phần cứng, mỗi bước được giải thích ở mục nào và đã được kiểm tới đâu.")

    sec(doc, "Bài toán", 2, "tq_bai_toan")
    para(doc, "OpenEye đã bỏ qua weight bằng 0 ở phần nhân, nhưng chỉ ở đó. Weight của mỗi PE trong một lượt được gửi "
              "thành một khối có độ dài cố định cho cả layer, bằng độ dài dense. Vì vậy:")
    bullets(doc, [
        "lượng DMA, chỗ trong bộ đệm và 98 chu kỳ gửi weight mỗi lượt không đổi dù có bao nhiêu số 0;",
        "phần nhân có giảm, nhưng các PE có số giá trị khác 0 khác nhau, và lượt phải chờ PE chậm nhất;",
        f"đo trên VGG16-narrow: 95 % weight bằng 0 chỉ giảm {num(100 * (1 - w95 / b11), 1)} % chu kỳ, phần nạp "
        f"weight giữ nguyên {fmt(lw_b)} chu kỳ."])
    para(doc, "Mục tiêu: để số 0 trong weight làm ngắn cả phần nạp và gửi weight, và để mọi PE có cùng tải.")

    sec(doc, "Ý tưởng chính", 2, "tq_y_tuong")
    para(doc, "Ràng buộc model sao cho mọi cột weight của PE, sau khi mã hoá CSC, có cùng một số word nhỏ (4 word thay "
              "vì 8 ở mức 50 %, 2 word ở mức 25 %). Khi đó khối của mỗi PE ngắn lại đúng tỉ lệ, mọi thứ phụ thuộc độ "
              "dài khối co theo, và mỗi activation khác 0 tốn cùng số chu kỳ ở mọi PE (⟦h:truoc_sau⟧). Đề xuất có "
              "ba tầng:")
    bullets(doc, [
        "Tầng model: một quy tắc trên từng cột weight của PE, dạng N:M dọc chiều filter. Model được chiếu về quy tắc "
        "rồi huấn luyện lại để giữ độ chính xác.",
        "Tầng toolchain (Python): dựng đúng các nhóm cột theo cấu hình phần cứng, đổi nhãn filter khi đổi bản dựng, "
        "và đặt độ dài khối bằng khối mã hoá dài nhất thay vì độ dài dense.",
        "Tầng phần cứng: bước đầu không sửa RTL, chỉ cần kiểm RTL chạy đúng với khối ngắn hơn. Sau đó, hai thay đổi "
        "RTL (đệm đôi SPad iact, giữ weight trong PE) đưa mỗi lượt tới sàn là thời gian gửi activation."])
    pic(doc, "truoc_sau", 16.5, "Ý tưởng trong một hình: khối của một PE và một lượt kiểu L3, hôm nay và dưới quy "
                                "tắc cột")

    sec(doc, "Luồng xử lý từ model tới phần cứng", 2, "tq_luong")
    para(doc, "⟦h:tong_quan⟧ là toàn bộ luồng, chia theo ba nơi chạy: huấn luyện (PyTorch), toolchain (Python của dự "
              "án) và phần cứng (RTL). Danh sách dưới hình giải thích từng bước và chỉ mục trình bày chi tiết.")
    pic(doc, "tong_quan", 16.8, "Luồng xử lý của đề xuất; số trong vòng tròn là thứ tự bước")
    steps = [
        ("①", "Bắt đầu từ một model dense đã huấn luyện (với VGG16-narrow: 90,72 % trên CIFAR-10)."),
        ("②", "Lấy nhóm cột từ cấu hình phần cứng: mapper quyết định filter nào chung một cột của PE (qua K và M0). "
              "Nhóm này là \"nhóm M\" của N:M (mục ⟦s:nhom_cot⟧)."),
        ("③", "Chiếu weight về quy tắc cột: mỗi cột giữ vị trí cuối và 2W − 1 giá trị |w| lớn nhất (mục ⟦s:quy_tac⟧, "
              "⟦s:chieu⟧)."),
        ("④", "Huấn luyện lại với mặt nạ để hồi phục độ chính xác: mặt nạ cố định cho 50 %, SR-STE cho 25 % (mục "
              "⟦s:huan_luyen⟧)."),
        ("⑤", "Nếu chạy trên bản dựng khác: đổi nhãn filter để mặt nạ khớp nhóm cột mới; nếu bản dựng có M0 nhỏ hơn, "
              "dùng mặt nạ lồng nhau (mục ⟦s:doi_nhan⟧, ⟦s:long_nhau⟧)."),
        ("⑥", "Xuất ONNX và đưa qua onnx2model như hôm nay: gộp BatchNorm, lượng tử int8. Lượng tử không phá quy tắc "
              "(mục ⟦s:luong_tu⟧)."),
        ("⑦", "Mã hoá CSC và đặt độ dài khối bằng khối mã hoá dài nhất của layer (phương án C, mục ⟦s:phuong_an_c⟧)."),
        ("⑧–⑪", "Trên phần cứng: DMA và bộ đệm weight ít word hơn, gửi weight mỗi lượt ngắn hơn và ẩn dưới phần gửi "
                "activation, phần nhân đều giữa các PE (mục ⟦s:khoi_dma⟧, ⟦s:kich_ban⟧). Giữa bước 7 và phần cứng "
                "là cổng kiểm P1: RTL phải khớp từng bit khi khối ngắn hơn dense."),
        ("⑫", "Sau đó, nếu được duyệt: đệm đôi SPad iact và giữ weight trong PE (mục ⟦s:kich_ban⟧, ⟦s:dung_luong⟧).")]
    for mark, text in steps:
        p = doc.add_paragraph(style="List Bullet")
        p.add_run(mark + " ").bold = True
        p.add_run(text)

    sec(doc, "Bản đồ tài liệu và trạng thái", 2, "tq_ban_do")
    para(doc, "Bảng dưới gom mỗi khối của đề xuất với phần lý thuyết, phần áp dụng, nơi phải sửa và mức đã kiểm. "
              "\"Đo\" là chạy trên dữ liệu thật (script hoặc RTL); \"ước lượng\" là tính từ mô hình, chưa chạy.")
    table(doc, ["Khối", "Lý thuyết", "Áp dụng", "Sửa ở đâu", "Trạng thái"], [
        ["Bài toán: khối cố định, PE lệch tải", "⟦s:lech_tai⟧", "⟦s:loi_it⟧", "–",
         "đo (RTL, 5 model × 2 chế độ): nạp weight không đổi; lệch tải từng PE chưa đo riêng"],
        ["Quy tắc cột (N:M dọc filter)", "⟦s:nm_dbb⟧", "⟦s:cau_noi⟧–⟦s:ten_goi⟧", "–",
         "đo: khớp bộ mã hoá, duyệt hết mọi cột"],
        ["Nhóm cột theo cấu hình", "⟦s:nm_dbb⟧", "⟦s:nhom_cot⟧", "hàm mới dùng chung (mapper)",
         "đo: K, M0 của 6 bản dựng"],
        ["Phép chiếu", "⟦s:chieu_ly⟧", "⟦s:chieu⟧", "train_cifar.py (chọn mặt nạ)",
         "đo: giữ 77,5 % / 47,2 % |w|"],
        ["Huấn luyện lại", "⟦s:ste⟧", "⟦s:huan_luyen⟧", "train_cifar.py", "chưa làm (P0): độ chính xác chưa biết"],
        ["Đổi nhãn filter", "⟦s:hoan_vi⟧", "⟦s:doi_nhan⟧", "onnx2model / xuất model", 
         "đo trên 6 bản dựng: 0 % cột vi phạm ở các layer cùng M0"],
        ["Mặt nạ lồng nhau", "⟦s:nm_dbb⟧", "⟦s:long_nhau⟧", "train_cifar.py", 
         "kiểm tính cộng dồn trên 200.000 cột ngẫu nhiên; chưa huấn luyện"],
        ["Khối = khối mã hoá dài nhất", "⟦s:nm_dbb⟧", "⟦s:phuong_an_c⟧", "layer_parameters.py, conv_wght_encoding.py",
         "chưa kiểm trên RTL (cổng P1)"],
        ["Lợi trên phần cứng", "⟦s:dataflow⟧", "⟦s:khoi_dma⟧–⟦s:dung_luong⟧", "– (bước đầu)",
         "ước lượng: cả mạng ≈ −31 % / −42 %"],
        ["Đệm đôi iact, giữ weight trong PE", "⟦s:dataflow⟧", "⟦s:kich_ban⟧, ⟦s:dung_luong⟧", "hdl/ (cần duyệt)",
         "đề xuất, chưa làm (P2, P3)"]],
        widths=[4.2, 1.7, 2.2, 4.0, 4.3])
    para(doc, "Phần còn lại đi theo thứ tự: lý thuyết chung (mục ⟦s:ly_thuyet⟧), OpenEye hôm nay (mục ⟦s:hom_nay⟧), "
              "ý tưởng (mục ⟦s:y_tuong⟧), thuật toán (mục ⟦s:thuat_toan⟧), phần cứng (mục ⟦s:phan_cung⟧), kế hoạch và "
              "rủi ro (mục ⟦s:ke_hoach⟧, ⟦s:rui_ro⟧).")

    # ------------------------------------------------------------------------------------------- 2 (theory)
    sec(doc, "Nền tảng lý thuyết", 1, "ly_thuyet")
    para(doc, "Mục này trình bày các khái niệm và thuật toán chung, chưa gắn với OpenEye: tích chập, độ thưa, định "
              "dạng nén, cách một bộ tăng tốc tổ chức phép tính, thưa có cấu trúc N:M, và các thuật toán chọn mặt "
              "nạ, huấn luyện, hoán vị. Từ mục ⟦s:hom_nay⟧ trở đi, tài liệu áp dụng từng khái niệm vào OpenEye; bảng "
              "ở mục ⟦s:cau_noi⟧ chỉ rõ khái niệm nào ứng với phần nào của OpenEye.")

    sec(doc, "Tích chập và phép nhân-cộng (MAC)", 2, "tich_chap")
    para(doc, "Một layer tích chập nhận activation vào a gồm C kênh, mỗi kênh H × W điểm, và có M filter, mỗi filter "
              "C × R × S weight. Mỗi điểm của activation ra o là tổng của C · R · S tích weight × activation trong một "
              "cửa sổ (⟦h:tich_chap⟧). Viết thành vòng lặp (bước nhảy 1, không đệm biên):")
    pic(doc, "tich_chap", 16, "Tích chập: activation vào, M filter, activation ra")
    code(doc, ["for m in 0 … M−1:                      # filter = kênh ra",
               "  for y in 0 … E−1, x in 0 … F−1:      # vị trí ra",
               "    for c in 0 … C−1, r in 0 … R−1, s in 0 … S−1:",
               "      o[m, y, x] += w[m, c, r, s] · a[c, y + r, x + s]      # 1 MAC"])
    para(doc, "Mỗi lần chạy thân vòng lặp là một phép nhân-cộng (MAC). Số MAC của layer là M · C · R · S · E · F. Ví "
              "dụ layer L3 của VGG16-narrow (C = 32, M = 64, R = S = 3, E = F = 16) có 4.718.592 MAC mỗi ảnh. Vì phép "
              "cộng giao hoán, thứ tự và cách chia các vòng lặp là tự do; mỗi cách sắp xếp và chia vòng lặp cho phần "
              "cứng gọi là một dataflow (mục ⟦s:dataflow⟧).")

    sec(doc, "Độ thưa: số 0 từ đâu ra, và lợi ích trên lý thuyết", 2, "do_thua")
    bullets(doc, [
        "Activation: hàm ReLU đặt mọi giá trị âm về 0, nên một phần lớn activation bằng 0 (VGG16-narrow: 25–68 % tuỳ "
        "layer, đo ngày 10/12).",
        "Weight: cắt tỉa (pruning) đặt các weight ít quan trọng về 0 rồi huấn luyện lại; nhiều mạng giữ được độ chính "
        "xác với 50–90 % weight bằng 0 (Han et al. 2015).",
        "Một MAC có một toán hạng bằng 0 thì cho kết quả 0, nên có thể bỏ. Nếu tỉ lệ khác 0 của weight là d_w và của "
        "activation là d_a (độc lập), chỉ cần khoảng d_w · d_a số MAC: 50 % weight và 50 % activation bằng 0 → còn "
        "25 % số MAC."])
    para(doc, "Trên phần cứng thật, mức lợi này thường không đạt được, vì ba lý do ở mục ⟦s:lech_tai⟧. Phần còn lại của "
              "mục này giải thích các cách người ta thu hẹp khoảng cách đó.")

    sec(doc, "Các mức cấu trúc của độ thưa", 2, "muc_thua")
    para(doc, "Viết weight của một layer thành ma trận: mỗi hàng là một filter, mỗi cột là một vị trí (c, r, s). Cùng "
              "mật độ 50 %, số 0 có thể phân bố theo nhiều mức ràng buộc (⟦h:muc_thua⟧):")
    pic(doc, "muc_thua", 16.5, "Các mức cấu trúc của độ thưa, cùng 50 % weight khác 0 (minh hoạ; hàng = filter, cột = vị trí c, r, s)")
    bullets(doc, [
        "Không cấu trúc (unstructured): weight nào cũng có thể bằng 0. Ở cùng tỉ lệ, kiểu này giữ độ chính xác tốt "
        "nhất, nhưng vị trí số 0 ngẫu nhiên.",
        "N:M: chia một chiều đã chọn thành nhóm M vị trí liên tiếp; mỗi nhóm có nhiều nhất N giá trị khác 0. Ví dụ 2:4 "
        "là 50 %. Ràng buộc chỉ nằm trong nhóm nhỏ nên vẫn khá linh hoạt.",
        "Khối (block): số 0 theo từng khối b × b; cả khối bằng 0 hoặc được giữ.",
        "Bỏ cả filter hay cả kênh (structured pruning, Li et al. 2017): mạng nhỏ lại, phần cứng nào cũng nhanh hơn, "
        "nhưng ở cùng tỉ lệ thì mất độ chính xác nhiều nhất."])
    para(doc, "Từ trái sang phải, ràng buộc chặt dần: phần cứng biết trước khối lượng việc nên dễ tăng tốc, nhưng phép "
              "cắt buộc phải bỏ cả những weight quan trọng. N:M nằm ở giữa: ràng buộc nhỏ, đủ đều để phần cứng tận "
              "dụng.")

    sec(doc, "Định dạng nén và metadata", 2, "dinh_dang")
    para(doc, "Để bỏ qua số 0, phần cứng phải biết các giá trị khác 0 nằm ở đâu. Thông tin vị trí đó gọi là metadata. "
              "⟦h:dinh_dang⟧ mã hoá cùng một vector theo bốn cách:")
    pic(doc, "dinh_dang", 16.5, "Cùng một vector, bốn định dạng và số bit (giá trị 8 bit, vị trí / số 0 đứng trước 4 bit)")
    bullets(doc, [
        "Dense: lưu cả số 0. Không có metadata, nhưng không bỏ được gì.",
        "Bitmap: 1 bit mỗi vị trí cho biết có giá trị hay không, cộng danh sách giá trị khác 0. Rẻ khi dày.",
        "Toạ độ: mỗi giá trị kèm vị trí của nó. Rẻ khi rất thưa.",
        "Run-length: mỗi giá trị kèm số số 0 đứng ngay trước nó; độ dài vector đã biết nên số 0 ở đuôi được suy ra. "
        "Nếu trường đếm chỉ có k bit, một đoạn hơn 2^k − 1 số 0 phải chèn thêm một ô đệm giá trị 0."])
    para(doc, "CSC (compressed sparse column) áp run-length cho từng cột của một ma trận và thêm một mảng địa chỉ cho "
              "biết mỗi cột nằm ở đâu, nên đọc được riêng một cột mà không cần giải mã cả ma trận. Eyeriss v2 dùng CSC "
              "cho cả weight lẫn activation, và OpenEye làm theo cách đó (mục ⟦s:cot_csc⟧).")

    sec(doc, "Bộ tăng tốc: mảng PE, bộ nhớ phân cấp và dataflow", 2, "dataflow")
    para(doc, "Một bộ tăng tốc CNN điển hình (⟦h:dataflow⟧, trái) gồm một mảng phần tử xử lý (PE), mỗi PE có bộ nhớ nhỏ "
              "riêng (scratchpad, SPad) và một khối MAC; một bộ đệm chung trên chip (global buffer, GLB); một mạng nối "
              "(NoC) phát dữ liệu từ GLB tới các PE; và DRAM ngoài chip. Đọc DRAM tốn năng lượng gấp nhiều lần đọc "
              "SPad (Sze et al. 2017), nên dữ liệu được đưa tới gần MAC rồi dùng lại nhiều lần.")
    pic(doc, "dataflow", 16.5, "Cấu tạo chung của một bộ tăng tốc (trái) và dataflow row-stationary của Eyeriss (phải)")
    para(doc, "Dataflow quyết định dữ liệu nào đứng yên trong PE. Weight-stationary giữ weight trong PE; output-"
              "stationary giữ psum (tổng từng phần); row-stationary của Eyeriss (Chen et al. 2016) chia tích chập 2D "
              "thành các tích chập 1D theo hàng: PE (r, e) nhân hàng r của filter với hàng r + e của activation. Hàng "
              "filter đứng yên trong PE, hàng activation đi theo đường chéo của mảng, psum cộng dọc cột PE để ra một "
              "hàng output (⟦h:dataflow⟧, phải). Eyeriss v2 (Chen et al. 2019) giữ ý đó, thêm mảng PE chia cụm, mạng nối "
              "linh hoạt, và PE xử lý trực tiếp dữ liệu CSC.")
    para(doc, "Phần cứng chạy theo lượt: nạp weight và activation vào SPad, nhân, rồi đưa psum ra. SPad nhỏ nên một "
              "layer cần nhiều lượt; nếu SPad không giữ được weight của cả layer thì weight phải được nạp lại ở mỗi "
              "lượt. Thời gian nạp là một phần của cái giá mà mục ⟦s:loi_it⟧ đo trên OpenEye.")

    sec(doc, "Vì sao thưa không cấu trúc khó tăng tốc", 2, "lech_tai")
    bullets(doc, [
        "Mất cân bằng tải: các PE chạy đồng bộ theo lượt, nên PE có nhiều giá trị khác 0 nhất quyết định thời gian; "
        "các PE khác ngồi chờ (⟦h:lech_tai⟧).",
        "Chỗ chứa và đường truyền cấp theo trường hợp xấu nhất: độ dài SPad, độ dài khối dữ liệu gửi cho mỗi PE thường "
        "cố định khi dựng phần cứng hoặc khi cấu hình layer. Nếu chúng không đổi theo dữ liệu thì số 0 không làm ngắn "
        "phần nạp.",
        "Metadata và truy cập không đều: giải mã vị trí tốn logic; chọn activation theo chỉ số ngẫu nhiên khó song "
        "song hoá."])
    pic(doc, "lech_tai", 15.5, "Mất cân bằng tải: cùng tổng khối lượng, thời gian của lượt do PE chậm nhất quyết định")
    para(doc, "Các bộ tăng tốc cho thưa không cấu trúc (SCNN, Parashar et al. 2017; Eyeriss v2) chấp nhận các chi phí "
              "này bằng phần cứng phức tạp hơn. Hướng thưa có cấu trúc làm ngược lại: ràng buộc model cho vừa phần "
              "cứng.")

    sec(doc, "Thưa có cấu trúc: N:M, khối giới hạn mật độ, thưa phân cấp", 2, "nm_dbb")
    pic(doc, "nm_dbb", 16.5, "N:M (a), khối giới hạn mật độ (b), thưa phân cấp và mặt nạ lồng nhau (c)")
    para(doc, "N:M (⟦h:nm_dbb⟧ a). Chia một chiều của tensor weight thành nhóm M phần tử liên tiếp; mỗi nhóm có nhiều "
              "nhất N giá trị khác 0, nên mật độ không quá N/M. GPU NVIDIA Ampere hỗ trợ 2:4 theo chiều kênh vào C: "
              "weight lưu dạng nén (giá trị khác 0 + chỉ số 2 bit trong nhóm), phần cứng dùng chỉ số chọn activation "
              "tương ứng, nên số phép nhân giảm đúng một nửa và luôn đều (Mishra et al. 2021). Vì mọi nhóm có cùng "
              "số giá trị, khối lượng việc biết trước và mọi đơn vị tính có cùng tải.")
    para(doc, "Khối giới hạn mật độ (⟦h:nm_dbb⟧ b). S2TA (Liu et al. 2022) gọi một nhóm là Density Bound Block (DBB): "
              "khối BZ phần tử có nhiều nhất NNZ giá trị khác 0. Phần cứng cấp chỗ cho NNZ giá trị; khối có ít hơn thì "
              "để trống chỗ thừa. S2TA áp DBB cho weight (cắt lúc huấn luyện) và cho activation (A-DBB: giữ NNZ "
              "activation lớn nhất mỗi khối lúc chạy) trên một mảng systolic.")
    para(doc, "Thưa phân cấp và mặt nạ lồng nhau (⟦h:nm_dbb⟧ c). HighLight (Wu et al. 2023) ghép nhiều mức ràng buộc, "
              "ví dụ chọn khối ở mức trên rồi N:M trong khối, để một phần cứng phủ được nhiều mật độ. Một tính chất "
              "đơn giản mà đề xuất này dùng: nếu mỗi nửa nhóm thoả N/2 : M/2 thì cả nhóm thoả N:M (tổng hai nửa không "
              "quá N). Vì vậy một mặt nạ chặt ở nhóm nhỏ dùng được cho mọi nhóm lớn hơn chứa nó.")
    para(doc, "Hai điều cần nhớ. Thứ nhất, chiều đặt nhóm không tuỳ ý: nó phải trùng chiều mà phần cứng đi qua weight "
              "khi tính, nếu không ràng buộc không làm phần cứng nhanh hơn (mục ⟦s:cau_noi⟧). Thứ hai, ở cùng mật độ, "
              "M càng lớn thì càng nhiều mặt nạ hợp lệ (mask diversity, Hubara et al. 2021), nên độ chính xác càng gần "
              "thưa không cấu trúc.")

    sec(doc, "Chọn mặt nạ: cắt theo độ lớn và phép chiếu", 2, "chieu_ly")
    para(doc, "Mặt nạ M là tensor 0/1 cùng hình dạng weight; model dùng w ⊙ M (nhân từng phần tử). Tiêu chí phổ biến "
              "và rẻ nhất là độ lớn |w|: weight nhỏ đóng góp ít vào output (Han et al. 2015). Chọn mặt nạ là bài toán "
              "chiếu w lên tập S các mặt nạ hợp lệ:")
    code(doc, ["M* = argmax  Σ |w| ⊙ M        với M ∈ S",
               "   (tương đương: làm nhỏ nhất phần |w| bị bỏ, ‖w − w ⊙ M‖₁)"])
    pic(doc, "chieu_ly", 16.5, "Phép chiếu theo độ lớn trên một nhóm 2:4 (a) và ba lịch cắt (b)")
    bullets(doc, [
        "Thưa không cấu trúc mật độ d: giữ d · n giá trị |w| lớn nhất của cả tensor.",
        "N:M: các nhóm không ràng buộc lẫn nhau, nên bài toán tách thành từng nhóm: giữ N giá trị |w| lớn nhất "
        "trong mỗi nhóm (⟦h:chieu_ly⟧ a). Lời giải này tối ưu cho tiêu chí trên.",
        "Ràng buộc phức tạp hơn (như quy tắc cột của đề xuất, mục ⟦s:chieu⟧) vẫn giải từng nhóm; chỉ tập S khác."])
    para(doc, "Lịch cắt (⟦h:chieu_ly⟧ b): cắt một lần rồi dùng ngay (one-shot) thường mất độ chính xác khi tỉ lệ cao; "
              "cắt rồi huấn luyện lại với mặt nạ cố định (fine-tune) hồi phục phần lớn; cắt dần trong lúc huấn luyện "
              "(Zhu & Gupta 2017) hoặc để mặt nạ thay đổi (SR-STE, mục ⟦s:ste⟧) cho kết quả tốt hơn ở tỉ lệ cao.")

    sec(doc, "Huấn luyện với mặt nạ: STE và SR-STE", 2, "ste")
    para(doc, "Hàm chọn mặt nạ không có đạo hàm dùng được (đạo hàm bằng 0 hầu khắp nơi). Straight-through estimator "
              "(STE, Bengio et al. 2013) bỏ qua phép nhân mặt nạ khi lan truyền ngược: gradient theo w̃ = w ⊙ M được "
              "dùng thẳng làm gradient theo w (⟦h:ste⟧). Nhờ đó cả weight đang bị cắt cũng được cập nhật; nếu một "
              "weight bị cắt lớn lên, nó có thể giành lại chỗ khi mặt nạ được tính lại ở bước sau.")
    pic(doc, "ste", 16, "Lan truyền xuôi với mặt nạ và lan truyền ngược kiểu STE")
    para(doc, "SR-STE (Zhou et al. 2021) thêm một số hạng điều hoà chỉ tác động lên weight đang bị cắt:")
    code(doc, ["w̃ = w ⊙ M(w)                                   (M tính lại mỗi bước)",
               "w ← w − η · ( ∂L/∂w̃ + λ · (1 − M) ⊙ w )        (η: tốc độ học, λ: hệ số điều hoà)"])
    para(doc, "Số hạng λ (1 − M) ⊙ w kéo dần các weight bị cắt về 0, nên mặt nạ ổn định dần thay vì đổi qua lại liên "
              "tục giữa các bước. Khác với fine-tune với mặt nạ cố định, SR-STE có thể huấn luyện từ đầu hoặc từ một "
              "model dense, và mặt nạ cuối cùng do quá trình học chọn.")

    sec(doc, "Hoán vị kênh", 2, "hoan_vi")
    para(doc, "N:M ràng buộc các weight trong cùng một nhóm. Weight nào chung nhóm phụ thuộc thứ tự các kênh, mà thứ tự "
              "này tự do: hoán vị kênh vào của một layer cùng với kênh ra (filter) của layer trước cho ra cùng một "
              "mạng. Pool & Yu (2021) tìm hoán vị sao cho các weight lớn không dồn vào cùng nhóm, nên phép chiếu giữ "
              "được nhiều |w| hơn. Trong ví dụ của ⟦h:hoan_vi⟧, phần |w| giữ lại tăng từ 56 % lên 88 %. Hoán vị làm một "
              "lần khi xuất model, không tốn gì lúc chạy.")
    pic(doc, "hoan_vi", 16, "Hoán vị kênh đổi weight nào chung nhóm (ví dụ 2 filter × 8 kênh, 2:4 theo kênh)")

    sec(doc, "Lượng tử int8", 2, "luong_tu")
    para(doc, "Bộ tăng tốc thường tính bằng số nguyên 8 bit: q = round(w / s), với s là hệ số tỉ lệ của layer hay của "
              "kênh. Số 0 vẫn là 0 sau lượng tử, còn weight rất nhỏ có thể bị làm tròn về 0: lượng tử chỉ thêm số 0, "
              "không bớt. Một ràng buộc dạng \"nhiều nhất N giá trị khác 0\" vì vậy không bị lượng tử phá. Ràng buộc "
              "của đề xuất có thêm một điều kiện về vị trí cuối, và cũng không bị phá (mục ⟦s:quy_tac⟧).")

    # ------------------------------------------------------------------------------------------- 3
    sec(doc, "OpenEye hôm nay: weight đi thế nào, thời gian đi đâu", 1, "hom_nay")
    sec(doc, "Đường đi của weight", 2, "duong_di")
    para(doc, "OpenEye theo kiến trúc Eyeriss v2 (mục ⟦s:dataflow⟧): mảng PE chia cụm, dữ liệu CSC, chạy theo lượt. "
              "⟦h:duong_weight⟧ là đường đi của weight trong một layer convolution, ở nền MNIST (CR 2, CC 2, X 4, Y 3; "
              "48 PE):")
    bullets(doc, [
        "DMA đọc luồng weight từ DRAM. Khối GET_WGHT gom 5 word 64 bit thành một hàng 288 bit (12 làn × 24 bit) và "
        "ghi vào bộ đệm weight (URAM). Bộ đệm giữ weight của cả layer.",
        "Mỗi lượt tính, bộ đệm gửi lại 96 hàng vào SPad weight của các PE: 98 chu kỳ. Đồng thời bộ chuyển iact gửi "
        "activation của lượt đó: 72 chu kỳ.",
        "PE chỉ bắt đầu nhân khi đã có đủ cả weight lẫn activation. Mỗi chu kỳ PE nhân một activation khác 0 với 2 "
        "weight (PARALLEL_MACS = 2)."])
    pic(doc, "duong_weight", 16.5, "Đường đi của weight hôm nay và ba chỗ quyết định weight bằng 0 có "
                                          "ích hay không")
    sec(doc, "Một lượt tính", 2, "mot_luot")
    n, total, w, i, mac, psum = PASSES["L3"]
    para(doc, f"Layer L3 của VGG16-narrow (16 × 16 × 32 → 64) chạy {n} lượt, mỗi lượt khoảng {total} chu kỳ (đo bằng "
              f"probe theo khối, doc/experiments/2026-12-10_fsm_overlap.md). ⟦h:mot_luot⟧ cho thấy: gửi weight ({w}) và "
              f"gửi iact ({i}) chạy song song; phần nhân ({mac}) chỉ bắt đầu sau khi gửi xong; đọc psum ({psum}) của "
              "lượt này chồng lên phần gửi của lượt sau. Phần nhân không bao giờ chạy cùng lúc với phần gửi.")
    pic(doc, "mot_luot", 16, "Một lượt của L3 (số đo, chu kỳ)")
    table(doc, ["Layer", "Số lượt", "Chu kỳ / lượt", "Gửi weight", "Gửi iact", "MAC", "Đọc psum"],
          [[k, fmt(v[0]), v[1], v[2], v[3], v[4], v[5]] for k, v in PASSES.items()],
          widths=[2, 2, 2.6, 2.4, 2.2, 1.6, 2], align_right=(1, 2, 3, 4, 5, 6))
    sec(doc, "Cột weight và định dạng CSC", 2, "cot_csc")
    para(doc, "Trong một lượt, mỗi PE giữ weight của 12 vị trí activation (4 kênh × 3 vị trí kx, ở một hàng kernel) "
              "cho M0 filter. Mỗi vị trí activation ứng với một cột: M0 weight, mỗi filter một weight (⟦h:cot_weight⟧). Khi "
              "activation ở vị trí đó khác 0, PE đọc cả cột và nhân 2 weight mỗi chu kỳ. Với VGG16-narrow ở nền MNIST, "
              "M0 = 16 ở mọi conv, nên một cột dense có 8 word và khối của một PE là 12 × 8 = 96 word.")
    para(doc, "Định dạng CSC (mục ⟦s:dinh_dang⟧) bỏ weight bằng 0: mỗi ô gồm giá trị 8 bit và overhead 4 bit = số weight 0 "
              "bị bỏ qua trước ô đó; mỗi word 24 bit chứa 2 ô. Bộ giải mã trong PE (data_pipeline_wght.v) đếm vị trí "
              "để biết cột kết thúc ở đâu, nên các số 0 ở đuôi cột phải được phủ bằng một ô kết thúc có giá trị 0. "
              "SPad địa chỉ ghi word cuối của mỗi cột.")
    pic(doc, "cot_weight", 16.5, "Weight của một PE trong một lượt (12 cột) và cách mã hoá một cột")
    sec(doc, "Vì sao weight bằng 0 hôm nay lợi ít", 2, "loi_it")
    para(doc, "Độ dài khối của mỗi PE do một thanh ghi duy nhất của layer quyết định (used_wght_per_PE, cận trên của "
              "vòng gửi weight trong OpenEye_FPGA.v). Toolchain đặt nó bằng độ dài dense và lấp phần dư bằng word "
              "FILLER (conv_wght_encoding.py): chỗ cấp theo trường hợp xấu nhất (mục ⟦s:lech_tai⟧). Vì vậy weight bằng 0 không làm ngắn DMA, không làm ngắn 98 chu kỳ gửi "
              "mỗi lượt; chúng chỉ bớt phần nhân. Đo trên VGG16-narrow (⟦h:thua_hom_nay⟧):")
    rows_s = []
    for nme in ("base", "w50_ft", "w70_ft", "w90_ft", "w95_ft"):
        rows_s.append([f"{num(rtl[('z', nme)], 1)} %", num(rtl[('acc', nme)], 2) + " %",
                       fmt(rtl[(nme, "11")]["total_cycles"]),
                       signed(100 * (rtl[(nme, '11')]['total_cycles'] / b11 - 1), 1),
                       fmt(rtl[(nme, "11")]["phases"]["load_wght"]["cycles"]), fmt(rtl[(nme, "10")]["total_cycles"])])
    table(doc, ["Weight = 0", "Độ chính xác chip", "(1,1) chu kỳ", "so gốc", "nạp weight (1,1)", "(1,0) chu kỳ"],
          rows_s, widths=[2.2, 2.8, 2.6, 1.8, 3, 2.6], align_right=(0, 1, 2, 3, 4, 5))
    pic(doc, "thua_hom_nay", 16.5, "Số đo: chu kỳ theo tỉ lệ weight bằng 0 (trái) và các pha ở chế độ "
                                          "(1,1) (phải): phần nạp weight không đổi")
    para(doc, f"Kể cả với 95 % weight bằng 0, chế độ (1,1) chỉ giảm {num(100 * (1 - w95 / b11), 1)} %, và phần nạp "
              f"weight vẫn là {fmt(lw_w)} chu kỳ. Chế độ (1,0) không bỏ qua weight 0 nên gần như phẳng.")

    # ------------------------------------------------------------------------------------------- 3
    sec(doc, "Ý tưởng: giới hạn số weight khác 0 trong mỗi cột", 1, "y_tuong")
    sec(doc, "Từ lý thuyết tới OpenEye: nhóm phải nằm dọc chiều filter", 2, "cau_noi")
    para(doc, "Mục ⟦s:nm_dbb⟧ nói chiều đặt nhóm N:M phải trùng chiều mà phần cứng đi qua weight. ⟦h:cau_noi⟧ so sánh "
              "hai kiểu phần cứng trên cùng một ma trận weight (hàng = filter, cột = kênh vào):")
    pic(doc, "cau_noi", 16.5, "Hai kiểu phần cứng, hai chiều đặt nhóm")
    bullets(doc, [
        "Bộ nhân tích vô hướng (tensor core, mảng systolic weight-stationary): với một filter, phần cứng nhân lần "
        "lượt các weight dọc chiều C với activation tương ứng rồi cộng. Muốn bỏ số 0 thì bỏ dọc C, nên N:M đặt theo C "
        "và chỉ số dùng để chọn activation.",
        "PE của Eyeriss v2 và OpenEye: lấy một activation khác 0 (bỏ activation 0 nhờ CSC của activation), nhân với cả "
        "cột weight của nó, tức M0 filter, và cộng vào M0 psum. Số chu kỳ cho activation đó bằng số ô CSC của cột "
        "(mục ⟦s:cot_csc⟧). Muốn bỏ số 0 đều đặn thì ràng buộc phải đặt dọc cột, tức dọc chiều filter."])
    para(doc, "Vì vậy 2:4 theo chiều C (kiểu NVIDIA) không giúp OpenEye nhiều: một cột vẫn có thể dày (mục ⟦s:ba_kieu⟧). "
              "Ràng buộc đúng chỗ là N:M dọc chiều filter, với nhóm là cột của PE, và với định dạng CSC thì còn phải "
              "tính chi phí của ô kết thúc cột (mục ⟦s:quy_tac⟧). Bảng dưới nối từng khái niệm chung với phần tương "
              "ứng của OpenEye và của đề xuất:")
    table(doc, ["Khái niệm chung", "Trong OpenEye / trong đề xuất", "Mục"], [
        ["Dataflow row-stationary, mảng PE chia cụm", "48 PE; mỗi lượt PE giữ weight của 12 vị trí × M0 filter",
         f"⟦s:dataflow⟧ → ⟦s:duong_di⟧"],
        ["CSC, run-length 4 bit", "ô (giá trị 8 bit, số 0 đứng trước 4 bit), 2 ô / word; SPad địa chỉ cột",
         "⟦s:dinh_dang⟧ → ⟦s:cot_csc⟧"],
        ["Mất cân bằng tải, chỗ cấp theo trường hợp xấu nhất", "một độ dài khối cho mọi PE của layer "
         "(used_wght_per_PE); lượt chờ PE chậm nhất", "⟦s:lech_tai⟧ → ⟦s:loi_it⟧"],
        ["N:M / khối giới hạn mật độ", "quy tắc theo cột M0 filter, có tính ô kết thúc", "⟦s:nm_dbb⟧ → ⟦s:quy_tac⟧"],
        ["Nhóm của N:M", "các filter chung một cột, do mapper quyết định (K, M0)", "⟦s:nm_dbb⟧ → ⟦s:nhom_cot⟧"],
        ["Phép chiếu theo độ lớn", "giữ vị trí cuối + 2W − 1 giá trị |w| lớn nhất mỗi cột",
         "⟦s:chieu_ly⟧ → ⟦s:chieu⟧"],
        ["Fine-tune mặt nạ cố định, SR-STE", "train_cifar.py --prune (50 %); SR-STE cho 25 %", "⟦s:ste⟧ → ⟦s:huan_luyen⟧"],
        ["Hoán vị kênh", "đổi nhãn filter π: chuyển mặt nạ giữa bản dựng, chọn filter ở vị trí cuối",
         "⟦s:hoan_vi⟧ → ⟦s:doi_nhan⟧"],
        ["Thưa phân cấp / mặt nạ lồng nhau", "mặt nạ 16 → 8 cho bản dựng có M0 nhỏ", "⟦s:nm_dbb⟧ → ⟦s:long_nhau⟧"],
        ["Cấp chỗ theo cận trên (DBB)", "độ dài khối = khối mã hoá dài nhất (phương án C)",
         "⟦s:nm_dbb⟧ → ⟦s:phuong_an_c⟧"],
        ["Lượng tử int8", "không phá quy tắc cột", "⟦s:luong_tu⟧ → ⟦s:quy_tac⟧"]],
        widths=[4.8, 9.0, 2.6])

    sec(doc, "Ba kiểu thưa", 2, "ba_kieu")
    para(doc, "⟦h:ba_kieu⟧ đặt ba kiểu thưa cùng mật độ 50 % lên weight của một PE và đếm số word mà bộ mã hoá của repo "
              "cần cho từng cột:")
    bullets(doc, [
        "Không cấu trúc: số giá trị trong mỗi cột thay đổi tự do. Khối phải theo PE dày nhất của cả layer, nên ngắn "
        f"lại ít hơn số weight bằng 0: đo với w50_ft (50 % weight bằng 0), khối dài nhất là {pct(ub50, 0)} khối "
        "dense (mục ⟦s:phuong_an_c⟧). Số beat mỗi activation cũng lệch nhau giữa các PE.",
        "N:M dọc chiều kênh C (kiểu 2:4 của NVIDIA, chuẩn trong tài liệu): giới hạn tổng của PE, nhưng một cột vẫn có "
        "thể có tới 16 giá trị, vì ràng buộc nằm dọc hàng chứ không dọc cột.",
        "N:M0 dọc chiều filter (đề xuất): giới hạn chính cột mà PE đọc. Mọi cột có đúng cùng số word, nên khối ngắn "
        "đúng một nửa và mọi activation khác 0 tốn cùng số beat."])
    pic(doc, "ba_kieu", 16.5, "Ba kiểu thưa cùng 50 % trên weight của một PE (minh hoạ; số word tính "
                                     "bằng bộ mã hoá của repo)")
    sec(doc, "Quy tắc chính xác", 2, "quy_tac")
    para(doc, "Vì bộ giải mã nhận ra cuối cột bằng cách đếm vị trí, số word của một cột phụ thuộc vào hai thứ: số giá "
              "trị khác 0 và việc vị trí cuối có bằng 0 hay không. Nếu vị trí cuối bằng 0 thì cần thêm một ô (ô kết "
              "thúc, hoặc tách một khoảng trống để ô đệm phủ số 0 cuối). Quy tắc:")
    code(doc, ["chi phí(cột) = (số weight khác 0) + (1 nếu vị trí cuối bằng 0)",
               "cột vừa W word  ⇔  chi phí(cột) ≤ 2W          (điều kiện: M0 ≤ 16)"])
    rule = an["rule"]
    rows_r = []
    for M0 in (16, 8, 4):
        rr = [x for x in rule if x["M0"] == M0]
        rows_r.append([str(M0), f"1 … {max(x['W'] for x in rr)}", fmt(sum(x["columns"] for x in rr)),
                       "đúng W" if all(x["max_words_rule"] == x["W"] for x in rr) else "SAI",
                       "≥ W + 1" if all(x["min_words_broken"] in (None, x["W"] + 1) for x in rr) else "SAI"])
    para(doc, "Kiểm bằng cách duyệt hết mọi cột (mọi tập vị trí khác 0) qua bộ mã hoá của repo:")
    table(doc, ["M0", "W", "Số cột kiểm", "Cột thoả quy tắc", "Cột vi phạm"], rows_r,
          widths=[1.5, 2, 3, 4, 4], align_right=(2,))
    pic(doc, "quy_tac", 16.5, "Bốn cột ví dụ (M0 = 16, W = 4): ô mà bộ mã hoá sinh ra và số word")
    para(doc, "Hai hệ quả quan trọng:")
    bullets(doc, [
        "Lượng tử int8 không bao giờ phá quy tắc: nếu một weight được giữ bị làm tròn về 0, số giá trị khác 0 giảm 1, "
        "còn phần phạt của vị trí cuối tăng nhiều nhất 1. Chi phí không tăng, nên không cần kẹp weight về ±1.",
        "Giữ vị trí cuối không bao giờ thiệt (mục ⟦s:chieu⟧): nếu bỏ trống, chỗ đó cũng bị ô kết thúc chiếm."])
    sec(doc, "Tên gọi, và so với N:M nhóm nhỏ", 2, "ten_goi")
    para(doc, "Ràng buộc này là N:M dọc chiều filter với M = M0 (8:16 cho 50 %, 4:16 cho 25 %), có thêm điều kiện "
              "về vị trí cuối; theo cách gọi của S2TA, đó là một khối giới hạn mật độ với khối là cả cột của PE (mục "
              "⟦s:nm_dbb⟧). Nhóm 16 lỏng hơn nhóm 4 nên giữ độ chính xác tốt hơn. Câu hỏi còn lại: dùng N:M nhóm nhỏ "
              "(2:4, 1:4) dọc chiều filter có được không? Bảng dưới đo số word mỗi cột của các mẫu qua bộ mã hoá của "
              "repo (M0 = 16, 20.000 cột ngẫu nhiên mỗi mẫu):")
    table(doc, ["Mẫu", "Mật độ", "Lý tưởng", "Nhỏ nhất", "Lớn nhất", "Trung bình"],
          [[p["pattern"], pct(p["density"], 0), num(p["ideal"], 0), p["min"], p["max"], num(p["mean"], 2)]
           for p in an["encoder_patterns"]], widths=[5.6, 1.8, 1.8, 1.8, 1.8, 2.2], align_right=(1, 2, 3, 4, 5))
    para(doc, "2:4 hay 1:4 thuần cần thêm một word ở các cột có số 0 ở đuôi, mà khối phải theo cột tệ nhất. Ràng buộc "
              "theo cột (giữ vị trí cuối) đạt đúng mức lý tưởng.")

    # ------------------------------------------------------------------------------------------- 4
    sec(doc, "Thuật toán đề xuất", 1, "thuat_toan")
    sec(doc, "Lấy nhóm cột từ mapper", 2, "nhom_cot")
    para(doc, "ràng buộc N:M đặt trên những nhóm vị trí cố định (mục ⟦s:nm_dbb⟧). Trong OpenEye, một nhóm là các filter chung một cột của PE, và mapper quyết định filter nào chung cột. Muốn mặt nạ đúng, thuật toán phải dựng lại đúng các nhóm đó.", bold_prefix="Nguyên lý: ")
    para(doc, "Filter nào chung một cột do mapper quyết định (wght_stream_mapper.py, write_dense_wght_data_storage). "
              "Với K = different_kernels_per_calculation (số kernel tính cùng lúc), filter f nằm ở vị trí j của cột "
              "thuộc nhóm (lượt p, o):")
    code(doc, ["f = p · M0 · K + j · K + o          (0 ≤ j < M0, 0 ≤ o < K)",
               "K = usable_pes // (⌈psum_size_x / NUM_GLB_PSUM⌉ · NUM_GLB_PSUM), 3 → 2, ≥ 4 → bội của 4,",
               "    chặn ở ⌈filters / 4⌉; K = 1 khi layer đủ rộng   (layer_parameters.py)"])
    para(doc, "K phụ thuộc kích thước ra của layer và cấu hình phần cứng (số cluster, NUM_GLB_PSUM = PEs_X), nên cùng "
              "một layer có cách gom nhóm khác nhau ở bản dựng khác nhau (⟦h:nhom_cot⟧ và bảng dưới, dựng LayerParameters "
              "của VGG16-narrow như testbench):")
    pic(doc, "nhom_cot", 16.5, "Các filter chung một cột với K = 1, 2, 4 (64 filter, M0 = 16)")
    table(doc, ["Bản dựng", "K của 13 conv", "M0"],
          [[p["config"], " ".join(str(k) for k in p["K"]), ", ".join(str(m) for m in sorted(set(p["M0"])))]
           for p in port], widths=[4.2, 8.5, 2.2])
    para(doc, "Vì vậy hàm lấy nhóm phải nhận cấu hình phần cứng làm tham số, và dùng chung cho huấn luyện, bộ kiểm và "
              "toolchain.")
    sec(doc, "Chiếu về quy tắc (chọn mặt nạ)", 2, "chieu")
    para(doc, "phép chiếu theo độ lớn, giải từng nhóm (mục ⟦s:chieu_ly⟧). Khác N:M thường ở chỗ vị trí cuối của cột có giá riêng (ô kết thúc), nên lời giải tối ưu luôn giữ vị trí cuối.", bold_prefix="Nguyên lý: ")
    para(doc, "Cho weight float w của một layer và ngân sách W word mỗi cột (W = M0/4 cho 50 %, M0/8 cho 25 %), mặt nạ "
              "giữ được nhiều |w| nhất là:")
    code(doc, ["với mỗi nhóm cột (p, o), mỗi kênh c, mỗi (ky, kx):",
               "    cột = [ w[f(p, o, j), c, ky, kx]  với j = 0 … M0−1 ]",
               "    giữ vị trí j = M0−1",
               "    giữ thêm 2W−1 vị trí có |w| lớn nhất trong j = 0 … M0−2",
               "    các vị trí còn lại → 0"])
    para(doc, "Vì sao luôn giữ vị trí cuối: một tập không chứa vị trí cuối có tối đa 2W − 1 phần tử (phần phạt chiếm "
              "chỗ còn lại). Thêm vị trí cuối vào tập đó không tốn word, nên với mọi thước đo độ quan trọng không âm, "
              "tập có vị trí cuối luôn tốt bằng hoặc hơn. Hệ quả: filter nằm ở vị trí cuối của mỗi nhóm được giữ ở "
              "mọi cột, tức là dense (1/16 số filter khi M0 = 16), còn 15 filter kia chia nhau 2W − 1 chỗ. Đây là "
              "phần thưởng, không phải chi phí.")
    pic(doc, "chieu", 16.5, "Thuật toán chiếu (trái) và một cột ví dụ (phải, minh hoạ)")
    sec(doc, "Huấn luyện", 2, "huan_luyen")
    para(doc, "cắt rồi huấn luyện lại, hoặc SR-STE (mục ⟦s:chieu_ly⟧, ⟦s:ste⟧). Chỉ thay phép chiếu N:M bằng phép chiếu theo cột ở mục ⟦s:chieu⟧.", bold_prefix="Nguyên lý: ")
    para(doc, "⟦h:huan_luyen⟧ là hai cách huấn luyện với quy tắc này:")
    bullets(doc, [
        "A. Chiếu một lần rồi huấn luyện lại với mặt nạ cố định. models/train_cifar.py đã có cơ chế này (--prune: mặt "
        "nạ theo độ lớn, áp lại sau mỗi bước); chỉ cần thay bước chọn mặt nạ bằng phép chiếu theo cột ở mục ⟦s:chieu⟧. "
        f"Bản không cấu trúc 50 % hồi phục từ {num(rtl[('acc', 'w50_os')], 2)} % (cắt một lần) lên "
        f"{num(rtl[('acc', 'w50_ft')], 2)} % (gốc {num(rtl[('acc', 'base')], 2)} %), nên cách A hợp cho mức 50 %.",
        "B. SR-STE (Zhou et al., ICLR 2021): giữ w dense, mỗi bước tính lại mặt nạ; gradient theo weight đã cắt "
        "được chuyển thẳng về w, cộng số hạng λ (1 − M) ⊙ w kéo dần weight bị cắt về 0. Mặt nạ được phép đổi trong "
        "lúc học. Dành cho mức 25 %, nơi cắt một lần mất nhiều hơn."])
    pic(doc, "huan_luyen", 16.5, "Hai cách huấn luyện dưới quy tắc cột")
    para(doc, "Để biết cái giá trước khi huấn luyện, dùng hai thước đo rẻ. Thứ nhất, phần |w| giữ lại khi chiếu model "
              "dense. Thứ hai, tỉ lệ cột vi phạm quy tắc của các checkpoint không cấu trúc đã có (nhóm theo bản dựng "
              "gốc, conv 1–12):")
    table(doc, ["Mật độ", "Không cấu trúc", "Quy tắc cột (khối 16)"],
          [["50 %", pct(l1[0.5]["unstructured"]), pct(l1[0.5]["block16"])],
           ["25 %", pct(l1[0.25]["unstructured"]), pct(l1[0.25]["block16"])]],
          widths=[2.5, 4, 5], align_right=(1, 2))
    table(doc, ["Checkpoint", "Weight = 0", "Cột vi phạm quy tắc 50 %", "Cột vi phạm quy tắc 25 %"],
          [[k, pct(v["zeros"], 0), pct(v["rule50"]), pct(v["rule25"])] for k, v in viol.items()],
          widths=[2.8, 2.4, 4.5, 4.5], align_right=(1, 2, 3))
    para(doc, "Ở 50 %, quy tắc mất ít hơn bản không cấu trúc khoảng 3 điểm |w|: kỳ vọng cách A hồi phục như w50_ft. Ở "
              "25 % chênh khoảng 7 điểm: cần huấn luyện lại đầy đủ, có thể cần SR-STE. Thước đo trực tiếp là độ chính "
              "xác int8 ngay sau khi chiếu, chưa huấn luyện lại (eval_int8.py, 10.000 ảnh), đặt cạnh w50_os. Thước đo "
              "này chỉ có ý nghĩa ở 50 %: ở 25 %, mọi cách cắt một lần đều sụp (w70_os 40,9 %, w80_os 17,2 %).")
    sec(doc, "Đổi nhãn filter", 2, "doi_nhan")
    para(doc, "hoán vị kênh (mục ⟦s:hoan_vi⟧), áp lên chiều filter: hoán vị filter của một layer cùng với kênh vào của layer sau.", bold_prefix="Nguyên lý: ")
    para(doc, "Thứ tự filter của một layer là tự do: hoán vị filter, cùng với bias, BatchNorm (đã gộp), ngưỡng "
              "activation và kênh vào của layer sau, cho ra cùng một mạng về số học. Quy tắc tính theo từng cột "
              "(mỗi kênh vào riêng), nên đảo kênh vào của layer sau không ảnh hưởng tới mặt nạ của layer đó. Phép đổi "
              "nhãn π đặt filter ở cột i, vị trí j của bản dựng A vào cột i, vị trí j của bản dựng B (⟦h:doi_nhan⟧).")
    pic(doc, "doi_nhan", 16.5, "Đổi nhãn filter giữa hai bản dựng (minh hoạ M0 = 4)")
    para(doc, "Đo với mặt nạ 50 % làm cho bản dựng gốc, đem sang 5 bản dựng khác:")
    table(doc, ["Bản dựng", "Không đổi nhãn: cột vi phạm", "Layer có vi phạm", "Có đổi nhãn: cột vi phạm",
                "Layer cùng M0"],
          [[p["config"], pct(p["violating_plain"]), f"{p['layers_violating']} / 12",
            pct(p["violating_relabelled"]) if p["violating_relabelled"] is not None else "–",
            f"{p['layers_same_M0']} / 12"] for p in port], widths=[3.8, 3.6, 2.6, 3.4, 2.4],
          align_right=(1, 2, 3, 4))
    para(doc, "Kết luận: mặt nạ gắn với M0 của từng layer, không gắn với bản dựng. Các bản dựng nhỏ thử ở đây đều có "
              "M0 = 16 và dùng chung một mặt nạ được. Bản dựng nhiều cluster (CR 8, CR 4 CC 4) có M0 = 8 hoặc 4 ở "
              "nhiều layer: cần mặt nạ lồng nhau (mục ⟦s:long_nhau⟧). Cùng phép đổi nhãn còn dùng để chọn filter nào nằm ở vị "
              "trí cuối: nên là filter quan trọng nhất, theo ý hoán vị kênh của Pool & Yu (NeurIPS 2021), chuyển sang "
              "chiều filter.")
    sec(doc, "Mặt nạ lồng nhau cho bản dựng có M0 nhỏ", 2, "long_nhau")
    para(doc, "mặt nạ lồng nhau (mục ⟦s:nm_dbb⟧, phần c). Ở đây nhóm con là nửa cột hoặc một phần tư cột.", bold_prefix="Nguyên lý: ")
    para(doc, "Chi phí của quy tắc cộng dồn được: nếu mỗi nửa cột (8 vị trí) thoả quy tắc ở mức của nó (chi phí ≤ 4) "
              "thì cả cột 16 thoả (chi phí ≤ 8). Lý do: chi phí cột 16 = số khác 0 của nửa đầu + chi phí nửa sau ≤ "
              "chi phí nửa đầu + chi phí nửa sau. Kiểm qua bộ mã hoá: "
              f"{fmt(an['subadditivity']['samples'])} cột ngẫu nhiên, không cột nào quá "
              f"{an['subadditivity']['max_words']} word. Một model huấn luyện với khối con nhỏ chạy được ở mọi M0 lớn "
              "hơn. Ý này cùng tinh thần với thưa phân cấp của HighLight (MICRO 2023).")
    pic(doc, "long_nhau", 16.5, "Khối lồng nhau (trái) và phần |w| giữ lại theo từng mức lồng (phải)")
    bullets(doc, [
        f"50 %: lồng tới 8 giữ {pct(l1[0.5]['block8'])} |w| (khối 16: {pct(l1[0.5]['block16'])}); lồng tới 4 còn "
        f"{pct(l1[0.5]['block4'])}. Chỉ lồng tới 4 khi thật sự cần bản dựng có M0 = 4.",
        f"25 %: lồng tới 4 suy biến ({pct(l1[0.25]['block4'])}: mỗi khối 4 chỉ còn vị trí cuối, 3/4 filter chết). "
        "Cũng không cần, vì mỗi word chứa 2 ô: ở M0 = 4, khối nhỏ nhất đã là 1 word mỗi cột (50 %). Một model 25 % "
        "lồng tới 8 tự thoả quy tắc 1 word mỗi cột ở M0 = 4."])
    sec(doc, "Độ dài khối: theo khối mã hoá dài nhất", 2, "phuong_an_c")
    para(doc, "phần cứng cấp chỗ theo cận trên của khối (mục ⟦s:nm_dbb⟧, phần b). Trong OpenEye, cận trên là độ dài khối của layer; thay vì đặt bằng độ dài dense, có thể lấy đúng khối mã hoá dài nhất.", bold_prefix="Nguyên lý: ")
    para(doc, "Toolchain không đặt cứng độ dài khối theo ngân sách, mà đặt bằng khối mã hoá dài nhất của layer (phương "
              "án C trong doc/experiments/2026-11-29_p1_design.md). Như vậy mọi mặt nạ đều chạy đúng; mặt nạ không "
              "khớp bản dựng chỉ mất một phần lợi. Phương án C cũng có ích ngay cho các model không cấu trúc đã có "
              "(⟦h:phuong_an_c⟧):")
    pic(doc, "phuong_an_c", 14, "Khối dài nhất theo phương án C: checkpoint không cấu trúc (đo) và "
                                       "quy tắc cột")
    table(doc, ["Model", "Weight = 0", "Khối dài nhất / dense", "Độ chính xác chip"],
          [[r["checkpoint"], pct(r["zeros"], 0), pct(r["block_words"] / r["dense_words"], 0),
            num(rtl[("acc", r["checkpoint"])], 2) + " %" if ("acc", r["checkpoint"]) in rtl else "–"]
           for r in an["unstructured_blocks"]] +
          [["quy tắc 50 %", "50 %", "50 %", "chưa đo (P0)"], ["quy tắc 25 %", "75 %", "25 %", "chưa đo (P0)"]],
          widths=[3.2, 2.6, 4.2, 3.6], align_right=(1, 2, 3))
    para(doc, "Muốn khối dài nhất còn 50 %, model không cấu trúc cần khoảng 70 % weight bằng 0; quy tắc cột đạt mức đó "
              "với 50 %. Nói cách khác, quy tắc cột giữ nhiều weight hơn ở cùng độ dài khối, và số beat mỗi activation "
              "đều nhau giữa các PE. ⟦h:di_dong⟧ đo trường hợp mặt nạ không khớp: mặt nạ của bản dựng gốc chạy trên bản "
              "dựng khác, không đổi nhãn:")
    pic(doc, "di_dong", 15.5, "Khối dài nhất so với khối dense khi chạy mặt nạ của bản dựng gốc trên "
                                     "bản dựng khác (không đổi nhãn)")
    note(doc, "Cách gán kênh vào PE trong hai phép đo này là xấp xỉ (4 kênh liền nhau mỗi PE); số thật cần toolchain "
              "mã hoá (bước P1).")

    # ------------------------------------------------------------------------------------------- 5
    sec(doc, "Phần cứng: được gì, và bước RTL tiếp theo", 1, "phan_cung")
    sec(doc, "Khối của PE và lượng DMA", 2, "khoi_dma")
    para(doc, "Khi mọi cột thoả quy tắc, khối của PE ngắn lại đúng tỉ lệ: 96 → 48 word (50 %) hoặc 24 word (25 %). Lượng "
              "DMA cho khối của một lượt tính theo định dạng: mỗi hàng 288 bit = 5 word 64 bit ở (1,1); 192 bit = 3 word "
              "ở (1,0) dense 8 bit (⟦h:khoi_dma⟧).")
    pic(doc, "khoi_dma", 16.5, "Khối của một PE mỗi lượt (trái) và số word DMA cho khối đó (phải)")
    table(doc, ["Định dạng", "Word DMA / khối", "so với (1,1) hôm nay", "so với (1,0)"],
          [[d[0], d[1], signed(100 * (d[1] / DMA_ROWS[0][1] - 1)), signed(100 * (d[1] / DMA_ROWS[1][1] - 1))]
           for d in DMA_ROWS], widths=[5, 3, 3.6, 3], align_right=(1, 2, 3))
    para(doc, "Model theo quy tắc nên chạy trên bản dựng (1,1); model dense chạy trên (1,0). Câu hỏi \"đặt (1,0) làm "
              "mặc định?\" nên trả lời theo loại model. Phần nhân bản weight cho từng cluster trên luồng DMA (2–10,7 "
              "lần, đo 30/11) không đổi; đó là việc riêng (bậc 1 của thiết kế lại đường weight ngày 30/11).")
    sec(doc, "Một lượt tính theo từng phương án", 2, "kich_ban")
    para(doc, "Ước lượng bằng mô hình mỗi lượt dựng từ số đo của L3: gửi weight = 96 · mật độ + 2, MAC = 88 · mật độ, "
              "phần khởi động / kết thúc = 19, đọc psum = 16, gửi iact = 72. Đọc psum hiện ẩn dưới phần gửi weight của "
              "lượt sau; khi weight được giữ trong PE thì không còn phần gửi đó, nên 16 chu kỳ đọc psum lộ ra. Mô hình giả định "
              "phần khởi động / kết thúc lượt không chồng được với gì; nếu chồng được, dòng giữ weight dense còn "
              "khoảng 104 (MAC + đọc psum).")
    pic(doc, "kich_ban", 16.5, "Một lượt kiểu L3 theo từng phương án (ước lượng, trừ dòng dense hôm nay)")
    table(doc, ["Phương án", "Dense", "Quy tắc 50 %", "Quy tắc 25 %", "Cần sửa RTL"],
          [[g, fmt(tot_by[(g, "dense")]), fmt(tot_by[(g, "50 %")]), fmt(tot_by[(g, "25 %")]), rtl_need]
           for g, rtl_need in (("Hôm nay (chỉ Python)", "không"), ("+ đệm đôi SPad iact", "có"),
                               ("+ giữ weight trong PE", "có"))],
          widths=[4.8, 1.8, 2.4, 2.4, 2.4], align_right=(1, 2, 3))
    bullets(doc, [
        "Chỉ với Python, quy tắc cột đã đưa phần gửi weight xuống dưới 72 chu kỳ: sàn của lượt chuyển sang gửi iact.",
        "Đệm đôi SPad iact một mình không giúp model dense (phần gửi weight 98 vẫn chặn), nhưng có ích khi quy tắc "
        "đã làm ngắn phần gửi weight. Lợi của nó tăng theo độ thưa.",
        "Giữ weight trong PE có ích cả với model dense, nếu dung lượng cho phép (mục ⟦s:dung_luong⟧).",
        f"Cả mạng VGG16-narrow (ảnh 0, chế độ (1,1), {fmt(an['profile_total'])} chu kỳ), chỉ Python: khoảng "
        f"{fmt(est[0.5][0])} chu kỳ ({num(100 * est[0.5][1], 0)} %) ở 50 % và {fmt(est[0.25][0])} chu kỳ "
        f"({num(100 * est[0.25][1], 0)} %) ở 25 %. Đây là ước lượng thô: mỗi conv lấy tỉ lệ của layer đã probe gần "
        "nó nhất, L0 giữ dense, phần nạp weight của conv co theo khối."])
    sec(doc, "Giữ weight trong PE: dung lượng", 2, "dung_luong")
    para(doc, "Để không phải gửi lại weight mỗi lượt, PE phải chứa mọi bộ weight của layer. Lý do: các lượt liên tiếp "
              "đổi nhóm kênh, nên một bộ weight chỉ được dùng lại sau 16–64 lượt. Với VGG16-narrow, số bộ là 2–64 "
              "(⟦h:dung_luong⟧). Một RAMB18 ở cấu hình 512 × 36 bit chứa 512 word 24 bit (ước lượng, chưa tổng hợp); SPad weight "
              "hiện là 256 word × 24 bit, chỉ dùng 33 % số bit của RAMB18.")
    pic(doc, "dung_luong", 16.5, "Số word mỗi PE cần để giữ weight cả layer (thang log), và tỉ trọng "
                                        "phần tính của từng layer")
    tot_c = sum(r["compute_cycles"] for r in cap)

    def share(limit, key):
        return sum(r["compute_cycles"] for r in cap if r[key] <= limit) / tot_c
    table(doc, ["Dung lượng mỗi PE", "Dense", "Quy tắc 50 %", "Quy tắc 25 %"],
          [[label, pct(share(lim, "words_dense"), 0), pct(share(lim, "words_50"), 0), pct(share(lim, "words_25"), 0)]
           for label, lim in (("256 word (SPad hôm nay)", 256), ("≈ 512 word (1 RAMB18)", 512),
                              ("≈ 1024 word (2 RAMB18)", 1024))],
          widths=[5.2, 2.6, 2.8, 2.8], align_right=(1, 2, 3))
    para(doc, "Bảng trên là tỉ trọng phần tính của các layer giữ được weight. Quy tắc cột là điều kiện để việc giữ "
              "weight khả thi, nhưng chỉ thành sự thật ở mức 25 % và/hoặc 2 RAMB18 mỗi PE. Mỗi PE thêm 1 RAMB18 là +24 RAMB36 cho 48 PE: "
              "bản dựng gốc từ 188 lên 212 / 312 RAMB36 trên ZU7EV.")
    sec(doc, "Những gì không cần làm, và một lưu ý cho sau này", 2, "khong_can")
    bullets(doc, [
        "Một định dạng weight \"gốc\" mới trong PE (chỉ số 2 bit theo nhóm) không cần cho VGG16-narrow: quy tắc cột "
        "đạt cùng số word mà không sửa RTL. Lợi còn lại của định dạng gốc chỉ khoảng 1 chu kỳ mỗi lượt.",
        "Nếu sau này vẫn làm định dạng gốc: bộ ghi data_pipeline_wght.v viết lại trường overhead của làn 0 vào SPad "
        "dữ liệu (dòng 414 và 424) mỗi khi overhead cộng dồn vượt M0, kể cả ở raw mode. Mọi định dạng đặt một chỉ "
        "số (không phải khoảng cách CSC) vào trường đó đều phải bỏ qua bước này."])

    # ------------------------------------------------------------------------------------------- 6
    sec(doc, "Kế hoạch và cổng kiểm", 1, "ke_hoach")
    pic(doc, "lo_trinh", 16.5, "Lộ trình đề xuất")
    table(doc, ["Bước", "Làm gì", "Kiểm gì", "RTL"], [
        ["P0", "Hàm lấy nhóm từ mapper (tham số: cấu hình phần cứng); phép chiếu; đổi nhãn qua onnx2model; huấn "
               "luyện 50 % (cách A) và 25 % (A, SR-STE); đối chứng: 2:4 chiều C, 2:4 chiều filter, không cấu trúc",
         "Độ chính xác int8 10.000 ảnh (sau chiếu và sau huấn luyện); đổi nhãn khớp từng bit với model gốc",
         "không"],
        ["P1", "Độ dài khối = khối mã hoá dài nhất (phương án C)",
         "RTL khớp từng bit khi khối ngắn hơn dense (cổng); ca: base chiếu 50 / 25 % (khối đầy), mặt nạ ngẫu nhiên "
         "chạm giới hạn với vị trí cuối bằng 0 (ô kết thúc, tách khoảng), w80_ft chiếu (khối nhiều FILLER); đo chu kỳ "
         "2–3 layer để kiểm mô hình mỗi lượt", "không"],
        ["P2", "Đệm đôi SPad iact", "Hồi quy đầy đủ; chu kỳ theo mô hình ⟦h:kich_ban⟧; Vivado", "có"],
        ["P3", "Giữ weight trong PE cho layer vừa dung lượng", "Như P2; dung lượng RAMB18 theo layer", "có"],
        ["P4", "Activation 8 bit trên đường tới PE (trường 4 bit luôn 0)",
         "Trước hết: đọc bộ chuyển iact để biết 72 chu kỳ bị chặn bởi độ rộng bus hay bởi NUM_GLB_IACT", "có"]],
        widths=[1.2, 6, 7, 1.2])

    # ------------------------------------------------------------------------------------------- 7
    sec(doc, "Rủi ro và câu hỏi mở", 1, "rui_ro")
    bullets(doc, [
        "Cổng P1 chưa được kiểm: RTL chưa từng chạy với khối CSC ngắn hơn khối dense ở cùng hình dạng layer. Rủi ro "
        "nằm ở PE và ở chỗ tua lại địa chỉ đọc giữa các lượt.",
        "Quy tắc chỉ đúng khi M0 ≤ 16. Với M0 lớn hơn, một đoạn hơn 15 số 0 cần thêm ô, nên phải thêm điều kiện "
        "khoảng cách giữa hai giá trị ≤ 15.",
        "Độ chính xác của mức 25 % chưa biết; các mốc không cấu trúc (chip, đã huấn luyện lại): 70 % → 89,36 %, "
        "80 % → 88,04 %.",
        "Mô hình mỗi lượt mới khớp với một điểm đo (w50_ft, giữ khối dense: ≈ −11 %, đo −10,5 %); con số −30 / −40 % "
        "phải đo ở P1.",
        "72 chu kỳ gửi iact: chưa rõ bị chặn bởi độ rộng bus hay bởi số GLB iact. Điều này quyết định lợi của P4.",
        "Dung lượng 512 word 24 bit mỗi RAMB18 là ước lượng (cấu hình 512 × 36); cần tổng hợp để chắc.",
        "Không dùng số năng lượng của S2TA (ASIC 65 nm) làm kỳ vọng cho OpenEye; OpenEye đo chu kỳ và tài nguyên "
        "FPGA. Muốn nói về năng lượng thì cần ước lượng công suất của Vivado với hoạt động thật."])

    # ------------------------------------------------------------------------------------------- 8
    sec(doc, "Tài liệu tham khảo", 1, "tham_khao")
    refs = [
        "V. Sze, Y.-H. Chen, T.-J. Yang, J. S. Emer, \"Efficient Processing of Deep Neural Networks: A Tutorial and "
        "Survey\", Proceedings of the IEEE, 2017.",
        "Y.-H. Chen, J. Emer, V. Sze, \"Eyeriss: A Spatial Architecture for Energy-Efficient Dataflow for Convolutional "
        "Neural Networks\", ISCA 2016.",
        "Y.-H. Chen, T.-J. Yang, J. Emer, V. Sze, \"Eyeriss v2: A Flexible Accelerator for Emerging Deep Neural "
        "Networks on Mobile Devices\", IEEE JETCAS 2019 (arXiv 1807.07928).",
        "A. Parashar et al., \"SCNN: An Accelerator for Compressed-sparse Convolutional Neural Networks\", ISCA 2017.",
        "S. Han, J. Pool, J. Tran, W. J. Dally, \"Learning both Weights and Connections for Efficient Neural "
        "Networks\", NeurIPS 2015.",
        "M. Zhu, S. Gupta, \"To prune, or not to prune: exploring the efficacy of pruning for model compression\", "
        "arXiv 1710.01878, 2017.",
        "H. Li, A. Kadav, I. Durdanovic, H. Samet, H. P. Graf, \"Pruning Filters for Efficient ConvNets\", ICLR 2017.",
        "T. Hoefler et al., \"Sparsity in Deep Learning: Pruning and growth for efficient inference and training in "
        "neural networks\", JMLR 2021.",
        "A. Mishra et al., \"Accelerating Sparse Deep Neural Networks\", arXiv 2104.08378, 2021.",
        "A. Zhou et al., \"Learning N:M Fine-grained Structured Sparse Neural Networks From Scratch\" (SR-STE), ICLR "
        "2021 (arXiv 2102.04010).",
        "Y. Bengio, N. Léonard, A. Courville, \"Estimating or Propagating Gradients Through Stochastic Neurons for "
        "Conditional Computation\" (STE), arXiv 1308.3432, 2013.",
        "J. Pool, C. Yu, \"Channel Permutations for N:M Sparsity\", NeurIPS 2021.",
        "I. Hubara et al., \"Accelerated Sparse Neural Training: A Provable and Efficient Method to Find N:M "
        "Transposable Masks\", arXiv 2102.08124, 2021.",
        "E. Elsen et al. (2020): kernel SpMM trên Arm Neon, cắt weight dọc chiều kênh ra theo khối để dùng lại input "
        "đã nạp; được dẫn trong Chu et al. 2025.",
        "C.-W. Chu, D.-Y. Hong, J.-J. Wu, \"Efficient Column-Wise N:M Pruning on RISC-V CPU\", arXiv 2507.17301, "
        "2025.",
        "Z.-G. Liu, P. N. Whatmough, Y. Zhu, M. Mattina, \"S2TA: Exploiting Structured Sparsity for Energy-Efficient "
        "Mobile CNN Acceleration\", HPCA 2022 (arXiv 2107.07983).",
        "Y. N. Wu et al., \"HighLight: Efficient and Flexible DNN Acceleration with Hierarchical Structured "
        "Sparsity\", MICRO 2023.",
        "G. Jeong et al., \"VEGETA: Vertically-Integrated Extensions for Sparse/Dense GEMM Tile Acceleration on "
        "CPUs\", HPCA 2023."]
    for k, ref in enumerate(refs, 1):
        doc.add_paragraph(f"[{k}] {ref}")

    resolve(doc)
    unused = set(FIG_PATHS) - set(FIG_NO)
    assert not unused, unused
    doc.save(OUT)
    print(OUT)
    print("estimate", {k: (round(v[0]), round(100 * v[1], 1)) for k, v in est.items()})


if __name__ == "__main__":
    build(only_figures="--figures" in sys.argv)
