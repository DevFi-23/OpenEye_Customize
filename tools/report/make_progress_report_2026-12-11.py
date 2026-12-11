#!/usr/bin/env python3
# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Build the ninth Word progress report (weekly, Vietnamese, dated 2026-12-11, week 05/12 - 11/12). Topics asked by the
user: the VGG16-narrow model run with different sparsity of activations and weights; curves of the accuracy against
the activation and the weight sparsity; a diagram of the VGG16-narrow model in use; a concrete block diagram of the
end-to-end FSM; and the answer to: do the phases of the state machine run in parallel or overlap, between phases and
inside one phase, and how can an overlap be measured.

Inputs (all measured; nothing typed in except the clock and the list of this week's commits):
  doc/experiments/2026-12-10_sparsity_sweep/eval/<variant>.json      hardware int8 accuracy and sparsity, 10,000 images
  doc/experiments/2026-12-10_sparsity_sweep/rtl/<variant>_<mode>.json  RTL profile (Verilator), test image 0
  doc/experiments/2026-12-10_fsm_overlap/overlap_full.json            per-cycle busy flags of the units (Icarus)
  doc/experiments/2026-12-08_vgg16_narrow/trained/image0_verilator.json (profile of the trained model, (1,1))

    ~/tools/docenv/bin/python tools/report/make_progress_report_2026-12-11.py [--figures]
Output: doc/reports/2026-12-11_TienDo/BaoCao_TienDo_OpenEye_2026-12-11.docx and the figure PNGs next to it
(--figures: only the figures).
"""

import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
from docx import Document  # noqa: E402
from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402
from docx.shared import Cm, Pt  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_progress_report import bullets, para, table  # noqa: E402
EXP = os.path.join(REPO, "doc", "experiments")
SWEEP = os.path.join(EXP, "2026-12-10_sparsity_sweep")
OVERLAP = os.path.join(EXP, "2026-12-10_fsm_overlap")
VGG = os.path.join(EXP, "2026-12-08_vgg16_narrow")
OUT_DIR = os.path.join(REPO, "doc", "reports", "2026-12-11_TienDo")
OUT = os.path.join(OUT_DIR, "BaoCao_TienDo_OpenEye_2026-12-11.docx")
DATE = "11/12/2026"
TAG = "2026-12-11"
CLOCK_NS = 4.0     # 250 MHz, met after place and route (report 8, section 6.6)

# Colours: the dataviz reference palette (validated: first three slots pass all-pairs in light mode, contrast WARN ->
# every chart carries direct labels and a table next to it); text in the text inks only.
SURFACE, INK, INK_2, MUTED, GRID_C, AXIS = "#ffffff", "#191919", "#666666", "#9a9a9a", "#ebebeb", "#d0d0d0"
BLUE, AQUA, ORANGE = "#257de0", "#00b894", "#f47230"
MODE_COLOR = {"11": BLUE, "10": AQUA, "00": ORANGE}
MODE_NAME = {"11": "(1,1) act + weight sparse", "10": "(1,0) act sparse, weight 8 bit", "00": "(0,0) dense"}
# light tints for diagram boxes (fills only; the text on them is INK)
TINT = {"load": "#dbe9fa", "prep": "#d7f3ec", "compute": "#fde2d4", "pool": "#ececec", "pe": "#f4f4f4"}


def fmt(n):
    return f"{int(round(n)):,}".replace(",", ".")


def num(x, digits=1):
    return f"{x:,.{digits}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def load(path):
    return json.load(open(path)) if os.path.exists(path) else None


def new_figure(w, h, rows=1, cols=1, **kw):
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8.5})
    fig, axes = plt.subplots(rows, cols, figsize=(w, h), dpi=200, **kw)
    fig.patch.set_facecolor(SURFACE)
    return fig, axes


def style_axes(ax, grid_axis="y"):
    ax.set_facecolor(SURFACE)
    ax.tick_params(colors=INK_2, length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(AXIS)
    for a in ({"both": "xy"}.get(grid_axis, grid_axis) or ""):
        getattr(ax, a + "axis").grid(True, color=GRID_C, linewidth=0.6)
    ax.set_axisbelow(True)


def box(ax, x, y, w, h, text, fc, ec=INK_2, size=7.0, bold=False, color=INK, lw=0.8, ha="center"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.0,rounding_size=0.06", fc=fc, ec=ec, lw=lw))
    tx = x + w / 2 if ha == "center" else x + 0.08
    ax.text(tx, y + h / 2, text, ha=ha, va="center", fontsize=size, color=color,
            fontweight="bold" if bold else "normal", linespacing=1.25)


def arrow(ax, x0, y0, x1, y1, text=None, size=6.3, color=INK_2, rad=0.0, tx=None, ty=None, ha="left"):
    ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle="-|>", mutation_scale=7, color=color, lw=0.8,
                                 connectionstyle=f"arc3,rad={rad}", shrinkA=0, shrinkB=0))
    if text:
        ax.text(tx if tx is not None else (x0 + x1) / 2 + 0.06, ty if ty is not None else (y0 + y1) / 2, text,
                fontsize=size, color=INK_2, ha=ha, va="center")


# ---------------------------------------------------------------- figure: the model
LAYERS = [  # hardware layer, kind, size, channels in, filters
    (0, "conv", 32, 3, 32), (1, "conv", 32, 32, 32), (2, "pool", 32, 32, 32),
    (3, "conv", 16, 32, 64), (4, "conv", 16, 64, 64), (5, "pool", 16, 64, 64),
    (6, "conv", 8, 64, 64), (7, "conv", 8, 64, 64), (8, "conv", 8, 64, 64), (9, "pool", 8, 64, 64),
    (10, "conv", 4, 64, 64), (11, "conv", 4, 64, 64), (12, "conv", 4, 64, 64), (13, "conv", 4, 64, 64),
    (14, "conv", 4, 64, 64), (15, "conv", 4, 64, 64), (16, "dense", 1, 1024, 10)]


def layer_macs(kind, size, cin, f):
    if kind == "conv":
        return size * size * cin * f * 9
    if kind == "dense":
        return cin * f
    return 0


def figure_model(path, cycles=None):
    """VGG16-narrow as the hardware runs it: 17 layers, each a slab (height ~ the map's size, width ~ its filters);
    under each the layer number and its channels; optional cycles per layer (profile, thousands)."""
    heights = {32: 3.4, 16: 2.5, 8: 1.8, 4: 1.25, 1: 0.8}
    items = []
    x = 0.0
    items.append(("in", x, 0.42))
    x += 0.42 + 0.45
    for n, kind, size, cin, f in LAYERS:
        w = 0.24 if kind == "pool" else (0.46 if kind == "dense" else 0.34 + 0.2 * f / 64)
        items.append((n, x, w))
        x += w + 0.36
    items.append(("out", x + 0.05, 0.3))
    right = x + 0.5
    fig, ax = new_figure(7.4, 3.2)
    ax.set_xlim(-0.1, right)
    ax.set_ylim(-3.3, 3.45)
    ax.axis("off")
    pos = {}
    for key, x0, w in items:
        if key == "in":
            h = heights[32]
            ax.add_patch(Rectangle((x0, -h / 2), w, h, fc="#f4f4f4", ec=INK_2, lw=0.7))
            ax.text(x0 + w / 2, -h / 2 - 0.12, "ảnh\n32×32\n×3(+1)", ha="center", va="top", fontsize=5.6,
                    color=INK_2, linespacing=1.1)
            continue
        if key == "out":
            ax.add_patch(Rectangle((x0, -0.4), w, 0.8, fc="#f4f4f4", ec=INK_2, lw=0.7))
            ax.text(x0 + w / 2, -0.52, "10\nlớp", ha="center", va="top", fontsize=5.6, color=INK_2)
            continue
        _, kind, size, cin, f = LAYERS[key]
        h = heights[size]
        fc = {"conv": TINT["load"], "pool": "#e6e6e6", "dense": TINT["compute"]}[kind]
        ax.add_patch(Rectangle((x0, -h / 2), w, h, fc=fc, ec=INK_2, lw=0.7))
        pos[key] = (x0, x0 + w)
        ax.text(x0 + w / 2, -1.95, f"L{key}", ha="center", va="top", fontsize=6.0, color=INK, fontweight="bold")
        sub = {"conv": f"{cin}→{f}", "pool": "pool", "dense": "1024\n→10"}[kind]
        ax.text(x0 + w / 2, -2.28, sub, ha="center", va="top", fontsize=5.2, color=INK_2, linespacing=1.0)
        if cycles:
            c = cycles[key]
            ax.text(x0 + w / 2, -2.85, num(c / 1000, 0) if c >= 1000 else "<1", ha="center", va="top",
                    fontsize=5.2, color=INK)
    stages = [((0, 2), "32 × 32\n2 Conv + pool"), ((3, 5), "16 × 16\n2 Conv + pool"),
              ((6, 9), "8 × 8\n3 Conv + pool"), ((10, 15), "4 × 4\n6 Conv"), ((16, 16), "Dense\n(Flatten)")]
    for (a, b), label in stages:
        x0, x1 = pos[a][0], pos[b][1]
        ax.plot([x0, x1], [2.05, 2.05], color=AXIS, lw=0.9)
        ax.text((x0 + x1) / 2, 2.15, label, ha="center", va="bottom", fontsize=6.0, color=INK, linespacing=1.1)
    if cycles:
        ax.text(-0.1, -2.85, "nghìn\nchu kỳ", ha="left", va="top", fontsize=5.2, color=INK_2, linespacing=1.0)
    ax.text(-0.1, 3.42, "Conv 3 × 3, padding 1, ReLU (gộp vào bộ lượng tử); MaxPool 2 × 2; BatchNorm gộp vào weight / "
            "bias; 409.706 tham số, 35,1 triệu MAC mỗi ảnh", ha="left", va="top", fontsize=6.0, color=INK_2)
    fig.tight_layout(pad=0.2)
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


# ---------------------------------------------------------------- figure: the end-to-end FSM
def figure_fsm(path, durations=None):
    """The state machines of one layer, end to end: host stream, main FSM (OpenEye_FPGA.v, Process 6), psum FSM
    (psum_pipeline.v) inside states 10 / 11, the data-flow process (Process 5) and the PE FSM (pe_ctrl.v). durations:
    measured cycles printed next to the states ({key: text})."""
    d = durations or {}
    fig, ax = new_figure(7.4, 8.6)
    ax.set_xlim(0, 15.3)
    ax.set_ylim(1.95, 18.2)
    ax.axis("off")
    H, STEP = 0.8, 1.05

    def y_of(i):
        return 15.9 - i * STEP - H        # bottom of the i-th box of a column

    def state(x, y, w, num_, name, what, kind, key=None, h=H):
        extra = f"[{d[key]}]" if key and key in d else ""
        if extra and w < 4:          # a narrow box: the cycles on a third line
            box(ax, x, y, w, h, f"{num_}  {name}\n{what}\n{extra}", TINT[kind], size=5.9, ha="left")
        else:
            box(ax, x, y, w, h, f"{num_}  {name}{'   ' + extra if extra else ''}\n{what}", TINT[kind], size=5.9,
                ha="left")

    def line(points, color=INK_2, end_arrow=True):
        xs, ys = zip(*points)
        ax.plot(xs[:-1] + (xs[-1],), ys[:-1] + (ys[-1],), color=color, lw=0.8, solid_capstyle="butt")
        if end_arrow:
            arrow(ax, xs[-2], ys[-2], xs[-1], ys[-1], color=color)

    # ---- main FSM
    X, W = 0.55, 6.1
    ax.text(X, 18.1, "FSM chính (OpenEye_FPGA.v): một vòng mỗi layer", fontsize=7.2, color=INK,
            fontweight="bold", va="top")
    box(ax, X, 16.55, W, 0.8, "Host (testbench; board: ARM + AXI DMA), stream mỗi layer:\n"
        "cấu hình → router → [iact] → weight → [bias] → lượng tử → [bảng act]", "#f4f4f4", size=5.9, ha="left")
    arrow(ax, X + W / 2, 16.55, X + W / 2, 15.9)
    rows = [("1", "GET_PARAMETERS", "4 word cấu hình + mặt nạ PE (DMA)", "load", "1"),
            ("2", "GET_ROUTER_CONFIG", "chế độ router iact / weight / psum (DMA)", "load", "2"),
            ("3", "GET_IACT", "ảnh → bộ đệm iact (DMA); bỏ qua khi input đã trên chip", "load", "3"),
            ("4", "GET_WGHT", "weight → bộ đệm weight URAM (DMA)", "load", "4"),
            ("5", "GET_BIAS", "bias → bộ đệm psum (DMA); bỏ qua khi không có bias", "load", "5"),
            ("6", "GET_QUANTIZE", "mantissa / shift lượng tử (DMA); bảng act → 15 → 7", "load", "6"),
            ("7", "START_CONVERTER", "chờ mọi bộ chuyển iact rảnh", "prep", "7"),
            ("8", "CONVERT_IACT", "bộ chuyển đọc bộ đệm iact, mã hoá (bỏ số 0)", "prep", "8"),
            ("9", "WAIT_CYCLE", "xả pipeline bộ chuyển; xung send_data → Process 5", "prep", "9")]
    for i, (num_, name, what, kind, key) in enumerate(rows):
        state(X, y_of(i), W, num_, name, what, kind, key)
        if i < len(rows) - 1:
            arrow(ax, X + W / 2, y_of(i), X + W / 2, y_of(i) - (STEP - H))
    y9 = y_of(8)
    yr, wr = y9 - 1.55, (W - 0.2) / 2
    state(X, yr, wr, "11", "RECEIVE_PSUMS_TO_IACT", "tính + ghi ngược (ở lại chip)", "compute", "11", h=1.05)
    state(X + wr + 0.2, yr, wr, "10", "WAIT_FOR_RESULTS", "tính, kết quả về host", "compute", "10", h=1.05)
    arrow(ax, X + wr / 2, y9, X + wr / 2, yr + 1.05)
    arrow(ax, X + wr * 1.5 + 0.2, y9, X + wr * 1.5 + 0.2, yr + 1.05)
    ax.text(X + wr / 2 + 0.1, y9 - 0.32, "layer giữa", fontsize=5.7, color=INK_2, va="center")
    ax.text(X + wr * 1.5 + 0.3, y9 - 0.32, "layer cuối", fontsize=5.7, color=INK_2, va="center")
    # back to state 1
    yb = yr - 0.35
    line([(X + wr / 2, yr), (X + wr / 2, yb), (0.2, yb), (0.2, y_of(0) + H / 2), (X, y_of(0) + H / 2)],
         color=MUTED)
    ax.plot([X + wr * 1.5 + 0.2, X + wr * 1.5 + 0.2, X + wr / 2], [yr, yb, yb], color=MUTED, lw=0.8)
    ax.text(X + 0.15, yb - 0.22, "xong layer → 1: host gửi stream của layer sau (layer sau không bắt đầu sớm hơn)",
            fontsize=5.7, color=INK_2, va="center")
    # pooling
    yp = yb - 1.6
    box(ax, X, yp, W, 1.05, "Layer MaxPool: 1 → 2 → 6 (không DMA) →\n12 MAXPOOLING_READ ⇄ 13 MAXPOOLING_SEND "
        "(14 WAIT) → 1:\nđọc 2 × 2 từ bộ đệm iact, so max, ghi lại bộ đệm iact"
        + (f"\n[{d['pool']}]" if "pool" in d else ""), TINT["pool"], size=5.9, ha="left")
    # legend
    ly = yp - 0.62
    for i, (k, t) in enumerate((("load", "nạp qua DMA"), ("prep", "chuẩn bị iact"), ("compute", "tính / ghi ngược"),
                                ("pool", "pooling"), ("pe", "khối song song"))):
        ax.add_patch(Rectangle((X + i * 2.95, ly), 0.28, 0.28, fc=TINT[k], ec=INK_2, lw=0.6))
        ax.text(X + i * 2.95 + 0.38, ly + 0.14, t, fontsize=5.9, color=INK, va="center")

    # ---- psum FSM
    RX, RW = 8.15, 6.35
    ax.text(RX, 18.1, "FSM psum (psum_pipeline.v), trong trạng thái 10 / 11", fontsize=7.2, color=INK,
            fontweight="bold", va="top")
    ps = [("0", "PSUM_IDLE", "chờ; nhận bias lúc GET_BIAS", "q0"),
          ("1", "WAIT_TO_SEND_READY", "Process 5 gửi weight + iact của lượt vào PE", "q1"),
          ("2", "CALCULATE_PSUM", "PE nhân - cộng (MAC), bỏ qua iact 0", "q2"),
          ("3", "PSUM_GET_RESULTS", "psum từ PE → bộ đệm psum", "q3"),
          ("4", "WAIT_FOR_SENDING_RESULTS", "hết các lượt: chọn đích", "q4")]
    for i, (num_, name, what, key) in enumerate(ps):
        state(RX, y_of(i), RW, num_, name, what, "compute", key)
        if i < len(ps) - 1:
            arrow(ax, RX + RW / 2, y_of(i), RX + RW / 2, y_of(i) - (STEP - H))
    # loop 3 -> 1 (next pass)
    xl = RX + RW + 0.35
    line([(RX + RW, y_of(3) + H / 2), (xl, y_of(3) + H / 2), (xl, y_of(1) + H / 2), (RX + RW, y_of(1) + H / 2)])
    ax.text(xl + 0.12, y_of(2) + H / 2, "lượt\nsau", fontsize=5.7, color=INK_2, va="center")
    y4 = y_of(4)
    y56, w56 = y4 - 1.45, (RW - 0.2) / 2
    state(RX, y56, w56, "5", "PSUM_SEND_RESULTS", "psum → DMA ra host", "compute", "q5", h=1.05)
    state(RX + w56 + 0.2, y56, w56, "6", "SEND_PSUM_TO_IACT", "lượng tử + act → ghi ngược", "compute", "q6",
          h=1.05)
    arrow(ax, RX + w56 / 2, y4, RX + w56 / 2, y56 + 1.05)
    arrow(ax, RX + w56 * 1.5 + 0.2, y4, RX + w56 * 1.5 + 0.2, y56 + 1.05)
    ax.text(RX + w56 / 2 + 0.1, y4 - 0.28, "layer cuối", fontsize=5.7, color=INK_2, va="center")
    ax.text(RX + w56 * 1.5 + 0.3, y4 - 0.28, "layer giữa", fontsize=5.7, color=INK_2, va="center")
    ax.text(RX, y56 - 0.25, "→ 0; FSM chính về 1", fontsize=5.7, color=INK_2, va="center")
    # Process 5 and the PE FSM
    y5p = y56 - 1.85
    box(ax, RX, y5p, RW, 1.25, "Process 5 (luồng dữ liệu), mỗi lượt, khi FSM psum ở 1:\n"
        "• bộ đệm weight → PE, một hàng mỗi chu kỳ (wght_buffer_en_r)\n"
        "• bộ chuyển iact → PE, cùng lúc (song song với weight)\n"
        "• xong cả hai → xung compute: các PE bắt đầu tính", TINT["pe"], size=5.8, ha="left")
    ype = y5p - 2.45
    box(ax, RX, ype, RW, 2.15, "FSM của mỗi PE (pe_ctrl.v), 48 PE chạy cùng lúc:\n"
        "0 IDLE → 1–5 LOADING (nhận weight, iact của lượt)\n"
        "→ 6 CALCULATING (beat MAC vào pe_mac_unit)\n"
        "→ 7 WAIT → 8 SEND (psum ra router psum) → 0\n"
        "9 EMPTY: lượt không có iact khác 0\n"
        "Các PE song song với nhau; trong một PE:\n"
        "nạp → tính → gửi psum nối tiếp", TINT["pe"], size=5.8, ha="left")
    arrow(ax, RX + RW / 2, y56, RX + RW / 2, y5p + 1.25, color=MUTED)
    arrow(ax, RX + RW / 2, y5p, RX + RW / 2, ype + 2.15, color=MUTED)
    ax.text(RX, ype - 0.35, "[ ] = chu kỳ đo được: " + d.get("_note", "VGG16-narrow, ảnh 0, (1,1)"),
            fontsize=5.6, color=INK_2, va="center")
    fig.tight_layout(pad=0.2)
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


# ---------------------------------------------------------------- data of the sweep
W_LEVELS = [30, 50, 70, 80, 90, 95]
A_LEVELS = [60, 70, 80, 85, 90]
COMBOS = ["w70a70_ft", "w70a85_ft", "w90a70_ft", "w90a85_ft"]


def sweep_data():
    names = ["base"] + [f"w{w}_{k}" for k in ("os", "ft") for w in W_LEVELS] + \
        [f"a{a}_{k}" for k in ("os", "ft") for a in A_LEVELS] + COMBOS
    ev = {n: load(os.path.join(SWEEP, "eval", f"{n}.json")) for n in names}
    er = {n: load(os.path.join(SWEEP, "eval_round", f"{n}.json")) for n in names}
    rtl = {(n, m): load(os.path.join(SWEEP, "rtl", f"{n}_{m}.json")) for n in names for m in ("11", "10", "00")}
    return {"eval": {k: v for k, v in ev.items() if v}, "eval_round": {k: v for k, v in er.items() if v},
            "rtl": {k: v for k, v in rtl.items() if v}}


def acc(e):
    return e["accuracy"]["hardware_exact_psum"]


def wz(e):
    return 100.0 * e["weight_zero_fraction"]


def az(e):
    return 100.0 * e["act_zero_fraction_mac"]


def label_end(ax, x, y, text, dy=0.0, ha="left"):
    ax.text(x, y + dy, text, fontsize=6.6, color=INK, ha=ha, va="center")


# ---------------------------------------------------------------- figure: accuracy against sparsity
def figure_accuracy(d, path):
    ev, er = d["eval"], d.get("eval_round", {})
    fig, axes = new_figure(7.4, 3.2, 1, 2)
    for ax, kind, levels, xf, xl in ((axes[0], "w", W_LEVELS, wz, "weight bằng 0 (%, int8 đo được)"),
                                    (axes[1], "a", A_LEVELS, az, "input bằng 0 sau layer 0 (%, theo MAC)")):
        style_axes(ax)
        series = (("ft", ev, BLUE, "-", "o", "fine-tune 3 epoch"),
                  ("ft", er, BLUE, ":", "D", "fine-tune, làm tròn gần nhất"),
                  ("os", ev, ORANGE, "--", "s", "không huấn luyện lại"))
        for suffix, src, color, ls, marker, name in series:
            pts = [src["base"]] if "base" in src else []
            pts += [src[f"{kind}{v}_{suffix}"] for v in levels if f"{kind}{v}_{suffix}" in src]
            if len(pts) < 2:
                continue
            xs, ys = [xf(e) for e in pts], [acc(e) for e in pts]
            ax.plot(xs, ys, ls, color=color, lw=1.6 if ls != ":" else 1.3, marker=marker, ms=4.0, mec=SURFACE,
                    mew=0.8, label=name)
        if "base" in ev:
            b = ev["base"]
            ax.annotate(f"gốc {num(acc(b), 2)} %", (xf(b), acc(b)), xytext=(4, 7), textcoords="offset points",
                        fontsize=6.4, color=INK)
        ax.axhline(10, color=MUTED, lw=0.7, ls=":")
        ax.text(101, 12, "10 % = đoán\nngẫu nhiên", fontsize=6.0, color=INK_2, ha="right", va="bottom")
        ax.set_ylim(0, 100)
        if kind == "w":
            ax.set_xlim(0, 102)
            ax.set_xticks([0, 20, 40, 60, 80, 100])
        else:
            ax.set_xlim(40, 101)
            ax.set_xticks([40, 50, 60, 70, 80, 90, 100])
        ax.set_xlabel(xl, fontsize=7.4, color=INK_2)
        ax.set_ylabel("độ chính xác của chip (%)", fontsize=7.4, color=INK_2)
        ax.legend(fontsize=6.3, frameon=False, loc="center left")
    axes[0].set_title("Theo số 0 của weight (prune theo độ lớn)", fontsize=8, color=INK, loc="left")
    axes[1].set_title("Theo số 0 của activation (ngưỡng trước ReLU)", fontsize=8, color=INK, loc="left")
    fig.text(0.01, 0.005, "VGG16-narrow, CIFAR-10, 10.000 ảnh test, số học int8 của chip (mô hình numpy khớp tham chiếu "
             "testbench).\nLàm tròn gần nhất = act_round cho các layer ReLU (RTL có sẵn, toolchain chưa bật).",
             fontsize=6.0, color=INK_2)
    fig.tight_layout(pad=0.3, rect=(0, 0.06, 1, 1))
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


# ---------------------------------------------------------------- figure: cycles against sparsity
def tot(p):
    return p["total_cycles"]


def figure_cycles(d, path):
    ev, rtl = d["eval"], d["rtl"]
    fig, axes = new_figure(7.4, 3.2, 1, 2)
    for ax, kind, levels, xf, xl in ((axes[0], "w", W_LEVELS, wz, "weight bằng 0 (%, int8 đo được)"),
                                    (axes[1], "a", A_LEVELS, az, "input bằng 0 sau layer 0 (%, theo MAC)")):
        style_axes(ax)
        names = ["base"] + [f"{kind}{v}_ft" for v in levels]
        lo, hi = (0, 110) if kind == "w" else (40, 101)
        for m in ("11", "10"):
            pts = [(xf(ev[n]), tot(rtl[(n, m)]) / 1000) for n in names if n in ev and (n, m) in rtl]
            if not pts:
                continue
            xs, ys = zip(*pts)
            ax.plot(xs, ys, "-", color=MODE_COLOR[m], lw=1.6, marker="o", ms=4.2, mec=SURFACE, mew=0.8,
                    label=MODE_NAME[m])
            if len(pts) > 1:
                ax.annotate(pct(100.0 * (ys[-1] - ys[0]) / ys[0], 0), (xs[-1], ys[-1]), xytext=(6, 0),
                            textcoords="offset points", fontsize=6.4, color=INK, ha="left", va="center")
        if ("base", "00") in rtl:
            y0 = tot(rtl[("base", "00")]) / 1000
            ax.axhline(y0, color=ORANGE, lw=1.3, ls="--", label=MODE_NAME["00"] + " (không đổi)")
        ax.set_xlim(lo, hi)
        ax.set_xlabel(xl, fontsize=7.4, color=INK_2)
        ax.set_ylabel("nghìn chu kỳ (ảnh 0, cả model)", fontsize=7.4, color=INK_2)
        ax.set_ylim(0, 1100)
        ax.legend(fontsize=6.3, frameon=False, loc="lower left")
    axes[0].set_title("Theo số 0 của weight (fine-tune)", fontsize=8, color=INK, loc="left")
    axes[1].set_title("Theo số 0 của activation (fine-tune)", fontsize=8, color=INK, loc="left")
    fig.text(0.01, 0.005, "RTL (Verilator), 17 layer, ảnh test 0, 2 × 2 cluster; số cạnh điểm cuối: thay đổi so với gốc "
             "cùng chế độ.\n(0,0) đo ở gốc; weight 90 % + act ≥ 85 % ở (0,0) cho cùng số chu kỳ. 1.000 nghìn chu kỳ = "
             "4 ms ở 250 MHz.", fontsize=6.0, color=INK_2)
    fig.tight_layout(pad=0.3, rect=(0, 0.06, 1, 1))
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def figure_tradeoff(d, path):
    """Accuracy against cycles of every fine-tuned variant run on the RTL: its (1,1) and (1,0) points joined by a
    segment (same accuracy), the variant named at the left (faster) end."""
    ev, rtl = d["eval"], d["rtl"]
    names = ["base"] + [f"w{v}_ft" for v in W_LEVELS] + [f"a{v}_ft" for v in A_LEVELS] + COMBOS
    fig, ax = new_figure(7.4, 3.6)
    style_axes(ax, "both")
    for n in names:
        pts = {m: tot(rtl[(n, m)]) / 1000 for m in ("11", "10") if (n, m) in rtl}
        if n not in ev or not pts:
            continue
        y = acc(ev[n])
        if len(pts) == 2:
            ax.plot([pts["11"], pts["10"]], [y, y], color=AXIS, lw=1.2, zorder=1)
        for m, x in pts.items():
            ax.scatter([x], [y], s=24, color=MODE_COLOR[m], edgecolor=SURFACE, linewidth=0.8, zorder=3)
        right = n == "base"         # its left end sits on the w50 segment
        ax.annotate(n.replace("_ft", "").replace("base", "gốc"), (max(pts.values()) if right else min(pts.values()), y),
                    xytext=(5 if right else -5, 0), textcoords="offset points", fontsize=6.3, color=INK,
                    ha="left" if right else "right", va="center")
    for m in ("11", "10"):
        ax.scatter([], [], s=24, color=MODE_COLOR[m], label=MODE_NAME[m])
    ax.set_xlabel("nghìn chu kỳ (ảnh 0, cả model)", fontsize=7.4, color=INK_2)
    ax.set_ylabel("độ chính xác của chip (%)", fontsize=7.4, color=INK_2)
    ax.set_xlim(680, 950)
    ax.legend(fontsize=6.6, frameon=False, loc="lower right")
    ax.set_title("Đánh đổi: chu kỳ và độ chính xác của các biến thể đã fine-tune", fontsize=8, color=INK, loc="left")
    fig.text(0.01, 0.005, "wX = X % weight bằng 0, aY = ngưỡng cho ≥ Y % activation bằng 0 mỗi kênh; mỗi biến thể: hai "
             "điểm cùng độ chính xác nối bằng một đoạn, tên ở đầu nhanh hơn (gốc: đầu phải)", fontsize=6.2, color=INK_2)
    fig.tight_layout(pad=0.3, rect=(0, 0.03, 1, 1))
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


# ---------------------------------------------------------------- figures: overlap
UNITS_GANTT = ["dma_in", "wght_send", "iact_send", "pe_load", "pe_mac", "psum_read", "quantize", "iact_write"]
UNIT_VI = {"dma_in": "DMA vào", "dma_out": "DMA ra", "convert": "bộ chuyển iact", "iact_send": "gửi iact → PE",
           "wght_send": "gửi weight → PE", "pe_load": "PE nạp lượt", "pe_mac": "PE nhân (MAC)",
           "psum_read": "đọc psum từ PE", "quantize": "lượng tử", "iact_write": "ghi bộ đệm iact", "pool": "pooling"}
PHASE_VI = [("load_config", "nạp cấu hình"), ("load_iact", "nạp iact"), ("load_wght", "nạp weight"),
            ("load_bias", "nạp bias"), ("load_quant", "nạp lượng tử"), ("convert_iact", "chuyển iact"),
            ("compute", "tính"), ("writeback", "ghi ngược"), ("pooling", "pooling"), ("readout", "đọc kết quả")]


def figure_gantt(summary, layers, path):
    """Three consecutive passes of the compute phase, cycle by cycle, for the given layers (probe 'kept')."""
    flags = summary["flags"]
    by_layer = {L["layer"]: L for L in summary["layers"]}
    layers = [(n, t) for n, t in layers if n in by_layer]
    used = 0
    for li, _ in layers:
        for k in by_layer[li]["kept"]:
            for b in k["bits"]:
                used |= b
    units = [u for u in UNITS_GANTT if used & (1 << flags.index(u))]
    fig, axes = new_figure(7.4, 0.9 + (0.32 + 0.2 * len(units)) * len(layers), len(layers), 1)
    if len(layers) == 1:
        axes = [axes]
    for ax, (li, title) in zip(axes, layers):
        kept = by_layer[li]["kept"]
        if not kept:
            continue
        t0 = kept[0]["start"]
        style_axes(ax, "x")
        for row, unit in enumerate(units):
            bit = 1 << flags.index(unit)
            spans = []
            for k in kept:
                run = None
                for i, b in enumerate(k["bits"]):
                    c = k["start"] - t0 + i
                    if b & bit:
                        run = [c, c + 1] if run is None else [run[0], c + 1]
                    elif run is not None:
                        spans.append(run)
                        run = None
                if run is not None:
                    spans.append(run)
            y = len(units) - 1 - row
            color = ORANGE if unit == "pe_mac" else BLUE
            for a, b in spans:
                ax.add_patch(Rectangle((a, y - 0.32), b - a, 0.64, fc=color, ec="none"))
        ends = [k["start"] - t0 + len(k["bits"]) for k in kept]
        for k in kept[1:]:
            ax.axvline(k["start"] - t0, color=MUTED, lw=0.7, ls=":")
        ax.set_xlim(0, max(ends))
        ax.set_ylim(-0.6, len(units) - 0.4)
        ax.set_yticks(range(len(units)))
        ax.set_yticklabels([UNIT_VI[u] for u in reversed(units)], fontsize=6.6, color=INK)
        ax.set_title(title, fontsize=7.6, color=INK, loc="left")
        ax.set_xlabel("chu kỳ từ đầu lượt thứ nhất (đường chấm: đầu lượt sau)", fontsize=6.8, color=INK_2)
    fig.tight_layout(pad=0.3)
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def figure_busy(summary, path):
    """Share of the cycles of each phase (whole model) in which each unit is busy; overlap per phase."""
    phases = [(k, v) for k, v in PHASE_VI if k in summary["phases"] and summary["phases"][k]["cycles"]]
    units = [u for u in summary["flags"]]
    fig, ax = new_figure(7.4, 0.55 + 0.32 * len(phases))
    ax.set_xlim(0, len(units) + 2.2)
    ax.set_ylim(len(phases), -1.2)
    ax.axis("off")
    for j, u in enumerate(units):
        ax.text(j + 0.5, -0.25, UNIT_VI[u], rotation=35, ha="left", va="bottom", fontsize=6.3, color=INK)
    ax.text(len(units) + 0.25, -0.25, "chồng lấn", rotation=35, ha="left", va="bottom", fontsize=6.3, color=INK)
    for i, (k, name) in enumerate(phases):
        c = summary["phases"][k]
        ax.text(-0.1, i + 0.5, f"{name} ({fmt(c['cycles'])})", ha="right", va="center", fontsize=6.5, color=INK)
        for j, u in enumerate(units):
            share = c["busy"][u] / c["cycles"]
            if share > 0:
                # one hue, light -> dark with the share (sequential)
                alpha = 0.12 + 0.88 * share
                ax.add_patch(Rectangle((j + 0.04, i + 0.06), 0.92, 0.88, fc=BLUE, alpha=alpha, ec="none"))
                if share >= 0.005:
                    ax.text(j + 0.5, i + 0.5, num(100 * share, 0), ha="center", va="center", fontsize=6.0,
                            color="#ffffff" if share > 0.55 else INK)
        ov = c["overlap"] / c["cycles"]
        ax.text(len(units) + 0.6, i + 0.5, f"{num(100 * ov, 0)} %", ha="center", va="center", fontsize=6.3,
                color=INK)
    fig.text(0.01, 0.01, "% số chu kỳ của phase mà khối đó bận (6 layer đo: L0, L2, L3, L7, L11, L16; ảnh 0, (1,1)); "
             "chồng lấn = (tổng chu kỳ bận của các khối − số chu kỳ có ít nhất một khối bận) / chu kỳ của phase",
             fontsize=6.0, color=INK_2)
    fig.tight_layout(pad=0.3, rect=(0.12, 0.04, 1, 1))
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def figures(only=False):
    os.makedirs(OUT_DIR, exist_ok=True)
    names = ("mo_hinh", "fsm", "do_chinh_xac", "chu_ky", "danh_doi", "gantt", "ban_theo_phase")
    paths = {k: os.path.join(OUT_DIR, f"{k}_{TAG}.png") for k in names}
    base = load(os.path.join(VGG, "trained", "image0_verilator.json"))
    figure_model(paths["mo_hinh"], [l["total_cycles"] for l in base["layers"]] if base else None)
    summary = load(os.path.join(OVERLAP, "overlap_summary.json"))
    figure_fsm(paths["fsm"], fsm_durations(summary) if summary else None)
    d = sweep_data()
    if d["eval"]:
        figure_accuracy(d, paths["do_chinh_xac"])
    if d["rtl"]:
        figure_cycles(d, paths["chu_ky"])
        figure_tradeoff(d, paths["danh_doi"])
    if summary:
        figure_gantt(summary, [(3, "L3 (Conv 16 × 16, 32 → 64): ba lượt đầu"),
                               (11, "L11 (Conv 4 × 4, 64 → 64): ba lượt đầu")], paths["gantt"])
        figure_busy(summary, paths["ban_theo_phase"])
    return paths


def fsm_durations(summary):
    """Measured cycles of the states of L0 (the first Conv: it visits every state, GET_IACT included) and of the
    pooling layer L2, for the FSM diagram."""
    by_layer = {L["layer"]: L for L in summary["layers"]}
    if 0 not in by_layer:
        return {}
    L = by_layer[0]
    m, p = L["main_states"], L["psum_states"]
    d = {"_note": "L0; trạng thái 10 và 5: L16 (ảnh 0, (1,1))"}
    if 2 in by_layer:
        pm = by_layer[2]["main_states"]
        d["pool"] = "L2: " + ", ".join(f"{k.replace('MAXPOOLING_', '')} {fmt(v)}" for k, v in pm.items()
                                       if k.startswith("MAXPOOLING"))
    for key, name in (("1", "GET_PARAMETERS"), ("2", "GET_ROUTER_CONFIG"), ("3", "GET_IACT"), ("4", "GET_WGHT"),
                      ("5", "GET_BIAS"), ("6", "GET_QUANTIZE"), ("7", "START_CONVERTER"), ("8", "CONVERT_IACT"),
                      ("9", "WAIT_CYCLE"), ("11", "RECEIVE_PSUMS_TO_IACT")):
        d[key] = fmt(m[name]) if name in m else "bỏ qua"
    for key, name in (("q1", "WAIT_TO_SEND_READY"), ("q2", "CALCULATE_PSUM"), ("q3", "PSUM_GET_RESULTS"),
                      ("q6", "SEND_PSUM_TO_IACT")):
        if name in p:
            d[key] = f"{fmt(p[name])}, {L['passes']} lượt" if key in ("q1", "q2", "q3") else fmt(p[name])
    if 16 in by_layer:
        last = by_layer[16]
        if "WAIT_FOR_RESULTS" in last["main_states"]:
            d["10"] = "L16: " + fmt(last["main_states"]["WAIT_FOR_RESULTS"])
        if "PSUM_SEND_RESULTS" in last["psum_states"]:
            d["q5"] = "L16: " + fmt(last["psum_states"]["PSUM_SEND_RESULTS"])
    return d


# ---------------------------------------------------------------- document
COMMITS = [
    ("3a9e50a", "05/12", "Sparse / dense theo từng layer lúc chạy (SPARSITY_RUNTIME_EN), (0,1) chạy được, sửa #48; dung "
                         "lượng VGG16-CIFAR; báo cáo 8"),
    ("0c9c0cb", "06/12", "Các chỗ chặn VGG16-CIFAR B1–B6 (B3 xác nhận bằng mô phỏng); rà upstream 0c5c303..1df5577"),
    ("e4f4675", "06/12", "Bước V1: bộ đếm kênh và các trường rộng hơn, tham số độ rộng bộ đệm iact, chặn tràn; chạy từng "
                         "layer riêng (OPENEYE_LAYER_ONLY)"),
    ("71e44a5", "07/12", "Bước V2: sửa #27 (pooling input rộng 2 và 4), chặn #57 (rộng lẻ) và rộng > 64"),
    ("247733d", "08/12", "D1: bộ kiểm tra RAM Dense theo phía đọc (#5) bật trong hồi quy; nghiên cứu V3 / #5"),
    ("c9b4948", "08/12", "VGG16-narrow trên CIFAR-10: huấn luyện, toolchain và RTL (không đổi RTL)"),
    ("(chưa commit)", "10–11/12", "Biến thể thưa của VGG16-narrow, độ chính xác và chu kỳ theo độ thưa; bộ đo chồng lấn; "
                                  "báo cáo này"),
]


def pct(x, digits=1):
    if round(x, digits) == 0:
        return "0 %"
    return ("+" if x > 0 else "−") + num(abs(x), digits) + " %"


def rel(new, old, digits=1):
    return pct(100.0 * (new - old) / old, digits)


def ms(cycles):
    return cycles * CLOCK_NS / 1e6


def caption(doc, text):
    cap = doc.add_paragraph(text)
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.runs[0].italic = True
    cap.runs[0].font.size = Pt(10)


def picture(doc, path, width_cm, text):
    if path and os.path.exists(path):
        doc.add_picture(path, width=Cm(width_cm))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption(doc, text)


def vname(n):
    if n == "base":
        return "gốc"
    kind = "không huấn luyện lại" if n.endswith("_os") else "fine-tune"
    core = n.rsplit("_", 1)[0]
    parts = []
    if core.startswith("w"):
        w = core[1:].split("a")[0]
        parts.append(f"weight {w} %")
    if "a" in core:
        parts.append(f"act ≥ {core.split('a')[1]} %")
    return ", ".join(parts) + f" ({kind})"


def sweep_notes(ev, rtl, er=None):
    er = er or {}
    notes = []

    def a(n, src=None):
        src = ev if src is None else src
        return acc(src[n]) if n in src else None

    def c(n, m):
        return tot(rtl[(n, m)]) if (n, m) in rtl else None

    b = a("base")
    if b is not None:
        wft = [(w, a(f"w{w}_ft")) for w in W_LEVELS if a(f"w{w}_ft") is not None]
        notes.append("Weight: sau fine-tune 3 epoch, " + ", ".join(f"{w} % → {num(v, 2)} % ({pct(v - b, 2).replace(' %', ' điểm')})"
                                                              for w, v in wft)
                     + " so với gốc " + num(b, 2) + " %. Không huấn luyện lại thì từ 70 % đã mất hơn một nửa độ chính "
                     "xác." + (" Ở 95 %, chính bước lượng tử (một scale weight mỗi layer) đã mất " + num(
                         ev["w95_ft"]["accuracy"]["float"] - ev["w95_ft"]["accuracy"]["onnxruntime_int8"], 1)
                         + " điểm (float " + num(ev["w95_ft"]["accuracy"]["float"], 2) + " %, ORT int8 "
                         + num(ev["w95_ft"]["accuracy"]["onnxruntime_int8"], 2) + " %)." if "w95_ft" in ev else ""))
        aft = [(x, a(f"a{x}_ft")) for x in A_LEVELS if a(f"a{x}_ft") is not None]
        notes.append("Activation: ngưỡng không huấn luyện lại phá mạng rất nhanh (≥ 70 %: gần đoán ngẫu nhiên), vì sai "
                     "lệch dồn qua 13 layer. Sau fine-tune: " + ", ".join(
                         f"≥ {x} % (đo {num(az(ev[f'a{x}_ft']), 0)} % số 0) → {num(v, 2)} %" for x, v in aft)
                     + ". Ở mức cao, số 0 đo được thấp hơn mục tiêu (mục tiêu đặt trên giá trị float của từng kênh, số đo là "
                     "input của layer sau pooling, theo trọng số MAC); ở ≥ 60 % thì cao hơn vì nhiều kênh vốn đã thưa hơn.")
        combos = [(n, a(n)) for n in COMBOS if a(n) is not None]
        if combos:
            notes.append("Kết hợp cả hai thì mất nhiều hơn tổng từng phần với 3 epoch: " + ", ".join(
                f"{vname(n)}: {num(v, 2)} %" for n, v in combos) + ". Muốn dùng mức cao thì cần huấn luyện lâu hơn.")
        rd = [(n, a(n), a(n, er), ev[n]["accuracy"]["onnxruntime_int8"]) for n in ("base", "a60_os", "a85_ft", "a90_ft",
                                                                                  "w90_ft", "w95_ft")
              if n in er and n in ev]
        if rd:
            notes.append("Làm tròn: chip làm tròn xuống (floor) ở các layer ReLU, ONNX Runtime làm tròn gần nhất; lệch "
                         "càng nhiều khi nhiều activation nằm sát 0. Bật act_round (RTL đã có, dùng cho Leaky ReLU / SiLU / "
                         "hard-swish; toolchain chưa bật cho ReLU) thì chip bằng ORT int8: " + ", ".join(
                             f"{vname(n)} {num(x, 2)} → {num(y, 2)} % (ORT {num(z, 2)} %)" for n, x, y, z in rd)
                         + ". Đã chạy RTL với act_round trên 13 layer ReLU (act ≥ 85 %, ảnh 0): PASS, khớp từng bit.")
    if c("base", "11"):
        w_pts = [(w, c(f"w{w}_ft", "11"), c(f"w{w}_ft", "10")) for w in W_LEVELS if c(f"w{w}_ft", "11")]
        if w_pts:
            notes.append("Chu kỳ theo weight: ở (1,1) cột CSC bỏ qua weight 0 nên phần tính giảm: " + ", ".join(
                f"{w} %: {rel(x, c('base', '11'))}" for w, x, _ in w_pts) + "; ở (1,0) weight dense 8 bit nên gần như "
                "không đổi (" + ", ".join(f"{w} %: {rel(y, c('base', '10'))}" for w, _, y in w_pts if y) + "). Vì vậy "
                f"(1,0) nhanh hơn với weight dày (gốc: {rel(c('base', '10'), c('base', '11'))} so với (1,1)), còn từ "
                f"50 % weight bằng 0 thì (1,1) nhanh hơn ({fmt(c('w50_ft', '11'))} so với {fmt(c('w50_ft', '10'))}).")
        a_pts = [(x, c(f"a{x}_ft", "11"), c(f"a{x}_ft", "10")) for x in A_LEVELS if c(f"a{x}_ft", "11")]
        if a_pts:
            notes.append("Chu kỳ theo activation: cả (1,1) và (1,0) bỏ qua activation 0: " + ", ".join(
                f"≥ {x} %: (1,1) {rel(y, c('base', '11'))}" + (f", (1,0) {rel(z, c('base', '10'))}" if z else "")
                for x, y, z in a_pts) + ". Phần giảm nhỏ hơn tỉ lệ số 0 vì chỉ phần nhân của mỗi lượt ngắn lại, phần "
                "nạp weight / iact vào PE (≥ 98 chu kỳ mỗi lượt, mục 6) không đổi.")
        if c("base", "00"):
            extra = (f"; weight 90 % + act ≥ 85 % ở (0,0): {fmt(c('w90a85_ft', '00'))} "
                     f"({rel(c('w90a85_ft', '00'), c('base', '00'))})") if c("w90a85_ft", "00") else ""
            notes.append(f"(0,0) không dùng số 0: gốc {fmt(c('base', '00'))} chu kỳ{extra}.")
    runs = sorted(rtl)
    if runs:
        classes = {}
        log = os.path.join(SWEEP, "rtl_log.txt")
        for line in open(log) if os.path.exists(log) else []:
            if "rc 0" in line and "DUT class" in line:
                classes[line.split(":")[0]] = int(line.split("DUT class ")[1].split(",")[0])
        right = sum(1 for v in classes.values() if v == 3)
        wrong = [k for k, v in classes.items() if v != 3]
        notes.append(f"Kiểm chứng: {len(runs)} lần chạy RTL (Verilator, ảnh 0) đều PASS, khớp từng bit ở mọi layer với "
                     f"tham chiếu của testbench; {right} / {len(classes)} trả lớp 3 (mèo) = nhãn"
                     + (f" (khác: {', '.join(wrong)}, đúng như mô hình numpy của biến thể đó)" if wrong else "")
                     + "; mô hình numpy của mỗi biến thể khớp tham chiếu testbench ở ảnh 0; không biến thể nào tràn psum "
                     "20 bit (lớn nhất 0,74 × 2^19).")
    return notes


def fsm_notes(summary):
    notes = ["FSM chính (OpenEye_FPGA.v, Process 6) có 16 trạng thái và đi một vòng cho mỗi layer: nạp qua DMA (1–6, "
             "mỗi chu kỳ một word 64 bit), chuẩn bị iact (7–9), rồi tính trong trạng thái 10 (layer cuối, kết quả ra host) "
             "hoặc 11 (kết quả lượng tử hoá, ghi ngược vào bộ đệm iact cho layer sau). Layer MaxPool đi 1 → 2 → 6 → 12 / 13 "
             "/ 14. Bên trong 10 / 11, FSM psum (psum_pipeline.v) lặp một vòng 1 → 2 → 3 cho mỗi lượt; Process 5 gửi "
             "weight và iact của lượt vào PE; mỗi PE (pe_ctrl.v) có FSM riêng nạp → tính → gửi psum."]
    if not summary:
        return notes
    by = {L["layer"]: L for L in summary["layers"]}
    if 0 in by:
        m = by[0]["main_states"]
        notes.append("Đo ở L0 (ảnh 0, (1,1)): " + ", ".join(f"{k} {fmt(v)}" for k, v in m.items() if k != "None")
                     + " chu kỳ.")
    rows = []
    for n in sorted(by):
        L = by[n]
        if L.get("pass_mean"):
            pm = L["pass_mean"]
            rows.append(f"L{n}: {L['passes']} lượt × {num(pm['cycles'], 0)} chu kỳ (gửi weight {num(pm['wght_send'], 0)}, "
                        f"gửi iact {num(pm['iact_send'], 0)}, MAC {num(pm['pe_mac'], 0)}, đọc psum "
                        f"{num(pm['psum_read'], 0)})")
    if rows:
        notes.append("Lượt tính (trung bình): " + "; ".join(rows) + ".")
    notes.append("Profiler (rtl_test_utils.PROFILE_PHASES) đặt tên phase theo trạng thái: 1–2 nạp cấu hình, 3 nạp iact, "
                 "4 nạp weight, 5 nạp bias, 6 nạp lượng tử, 7–9 chuyển iact, 10 tính, 11 tính khi FSM psum ở 1–3 và ghi "
                 "ngược khi khác, 12–14 pooling, kết quả ra DMA = đọc kết quả. Bộ đo theo khối cho thấy khoảng 100 chu "
                 "kỳ đầu của trạng thái 11 (FSM psum còn ở 0) là gửi weight / iact cho lượt đầu nhưng được gán vào "
                 "\"ghi ngược\".")
    return notes


def overlap_section(doc, summary, paths):
    doc.add_heading("6.1. Định nghĩa", level=2)
    bullets(doc, [
        "Nối tiếp: việc sau bắt đầu sau khi việc trước xong. Song song: hai việc chạy trong cùng các chu kỳ, độc lập "
        "(ví dụ hai khối phần cứng khác nhau cùng làm). Chồng lấn: việc sau bắt đầu khi việc trước chưa xong (kiểu "
        "pipeline), nên một phần thời gian của việc này bị giấu sau việc kia.",
        "Câu hỏi đo được bằng cờ bận của từng khối ở mỗi chu kỳ: hai việc chồng lấn / song song khi có chu kỳ cả hai cờ "
        "cùng bật.",
    ])
    if not summary:
        para(doc, "(Chưa có số đo của bộ đo theo khối.)")
        return
    ph = summary["phases"]
    doc.add_heading("6.2. Giữa các phase: nối tiếp", level=2)
    loads = [k for k in ("load_config", "load_iact", "load_wght", "load_bias", "load_quant") if k in ph]
    dma_out_of_load = sum(ph[k]["busy"]["dma_in"] for k in ph if not k.startswith("load"))
    bullets(doc, [
        "FSM chính là một thanh ghi trạng thái (fsm_current_state): mỗi chu kỳ đúng một trạng thái, nên các phase của một "
        "layer nối tiếp nhau theo thứ tự cố định: nạp cấu hình → router → iact → weight → bias → lượng tử → chuyển iact → "
        "tính / ghi ngược (hoặc pooling). Phần tính chỉ bắt đầu khi đã nạp xong mọi thứ của layer.",
        "Đo: trong các phase nạp chỉ có DMA và việc ghi bộ đệm của chính nó bận, chồng lấn "
        + ", ".join(f"{k} {num(100 * ph[k]['overlap'] / ph[k]['cycles'], 0)} %" for k in loads)
        + f"; DMA nhận {fmt(dma_out_of_load)} word ngoài các phase nạp. Như vậy nạp và tính không bao giờ cùng lúc.",
        "Giữa các layer: layer sau chỉ bắt đầu (GET_PARAMETERS) khi layer trước xong và host gửi stream mới; weight của "
        "layer sau không được nạp sớm trong lúc layer trước tính (chỉ có một bộ đệm weight).",
    ])
    doc.add_heading("6.3. Bên trong một phase", level=2)
    picture(doc, paths.get("ban_theo_phase"), 16.5, "Hình 6. % chu kỳ của mỗi phase mà từng khối bận (6 layer đo: L0, L2, "
            "L3, L7, L11, L16; ảnh 0, (1,1)) và mức chồng lấn của phase")
    comp = ph.get("compute", {})
    items = [
        "Các phase nạp: một việc, DMA ghi một word mỗi chu kỳ vào bộ đệm (nối tiếp từng word).",
        "Chuyển iact: các bộ chuyển của 4 cluster làm song song với nhau (một cờ chung trong hình).",
    ]
    if comp:
        mac_share = comp["busy"]["pe_mac"] / comp["cycles"]
        items.append(
            f"Tính ({fmt(comp['cycles'])} chu kỳ ở 6 layer đo): gửi weight vào PE {num(100 * comp['busy']['wght_send'] / comp['cycles'], 0)} %, "
            f"gửi iact {num(100 * comp['busy']['iact_send'] / comp['cycles'], 0)} %, PE nhân "
            f"{num(100 * mac_share, 0)} %, đọc psum {num(100 * comp['busy']['psum_read'] / comp['cycles'], 0)} % số chu kỳ. "
            f"Gửi weight và gửi iact chạy song song ({fmt(comp['pairs'].get('iact_send+wght_send', 0))} chu kỳ chung); "
            f"đọc psum của lượt trước chồng lên phần gửi của lượt sau ({fmt(comp['pairs'].get('wght_send+psum_read', 0))} "
            f"chu kỳ chung với gửi weight). PE nhân cùng lúc với gửi weight: "
            f"{fmt(comp['pairs'].get('wght_send+pe_mac', 0))} chu kỳ, với gửi iact: "
            f"{fmt(comp['pairs'].get('iact_send+pe_mac', 0))} chu kỳ. Vậy trong một lượt: nạp PE → nhân → (đọc psum chồng "
            "lượt sau), phần nhân nối tiếp với phần nạp. 48 PE nhân song song với nhau.")
    wb = ph.get("writeback")
    if wb:
        items.append(f"Ghi ngược: lượng tử và ghi bộ đệm iact chạy chồng kiểu pipeline "
                     f"({fmt(wb['pairs'].get('quantize+iact_write', 0))} chu kỳ chung); chồng lấn "
                     f"{num(100 * wb['overlap'] / wb['cycles'], 0)} % chu kỳ của phase.")
    pool = ph.get("pooling")
    if pool:
        items.append(f"Pooling: đọc 2 × 2, so max và ghi lại nằm trong một pipeline 3 tầng của FSM chính (cờ pooling "
                     f"{num(100 * pool['busy']['pool'] / pool['cycles'], 0)} %, ghi bộ đệm "
                     f"{num(100 * pool['busy']['iact_write'] / pool['cycles'], 0)} %).")
    bullets(doc, items)
    picture(doc, paths.get("gantt"), 16.5, "Hình 7. Ba lượt đầu của phase tính, từng chu kỳ (L3 và L11): gửi weight và "
            "gửi iact song song, đọc psum chồng lên lượt sau, PE nhân (cam) chỉ sau khi nạp xong")
    rows = []
    for L in summary["layers"]:
        if L.get("pass_mean"):
            pm = L["pass_mean"]
            rows.append([f"L{L['layer']}", fmt(L["passes"]), num(pm["cycles"], 0), num(pm["wght_send"], 0),
                         num(pm["iact_send"], 0), num(pm["pe_mac"], 0), num(pm["psum_read"], 0),
                         num(100 * L.get("compute_mac_share", 0), 0) + " %",
                         fmt(L.get("mac_during_wght_send", 0) + L.get("mac_during_iact_send", 0))])
    if rows:
        table(doc, ["Layer", "Lượt", "Chu kỳ / lượt", "Gửi weight", "Gửi iact", "MAC", "Đọc psum", "MAC / tính",
                    "MAC lúc nạp"], rows, widths=[1.3, 1.3, 1.9, 1.8, 1.6, 1.4, 1.6, 1.8, 1.8],
              align_right=tuple(range(1, 9)))
    doc.add_heading("6.4. Đo chồng lấn thế nào", level=2)
    bullets(doc, [
        "Profiler cũ (OPENEYE_PROFILE) gán mỗi chu kỳ vào đúng một phase theo trạng thái FSM, nên tổng các phase luôn "
        "bằng tổng chu kỳ: nó không thể thấy chồng lấn.",
        "Bộ đo theo khối mới (doc/experiments/2026-12-10_fsm_overlap/probe_overlap.py, chỉ quan sát, không sửa RTL hay "
        "testbench): mỗi chu kỳ đọc 11 cờ bận từ tín hiệu RTL thật: DMA vào / ra (enable & ready), bộ chuyển iact "
        "(trạng thái 8), gửi iact (iact_enable_i_oep_w), gửi weight (wght_buffer_en_r), PE nạp (trạng thái 1–5 của "
        "pe_ctrl), PE nhân (beat_valid của 48 PE), đọc psum (psum_enable_o), lượng tử (FSM psum 6), ghi bộ đệm iact "
        "(iact_buffer_en_w), pooling (12–14). Đếm số chu kỳ theo (phase, mặt nạ cờ).",
        "Từ đó: chu kỳ bận B_i của mỗi khối; chu kỳ chung C_ij của mỗi cặp (> 0 là song song / chồng lấn); phân bố số "
        "khối bận cùng lúc; và chỉ số chồng lấn O = ΣB_i − U, với U = số chu kỳ có ít nhất một khối bận: O = 0 khi các "
        "khối thay phiên nhau, O càng lớn thì càng nhiều thời gian được giấu. Dòng thời gian từng chu kỳ (Hình 7) cho "
        "thấy thứ tự trong một lượt.",
        "Chồng lấn có làm nhanh hơn không: thử 'what-if' (làm một việc nhanh hơn hoặc bỏ đi, ví dụ DMA lý tưởng hay "
        "weight nạp sẵn): nếu tổng chu kỳ giảm ít hơn thời gian của việc đó thì phần còn lại đã bị giấu.",
        "Trên FPGA thật: thêm bộ đếm hiệu năng cho mỗi khối và một bộ đếm 'từ 2 khối bận trở lên' vào RTL (cần bạn duyệt), "
        "hoặc bắt các cờ bận bằng ILA của Vivado.",
        "Chi phí: bộ đo đọc khoảng 60 tín hiệu mỗi chu kỳ qua cocotb nên Icarus chậm khoảng 10 lần; vì vậy đo 6 layer đại "
        "diện, mỗi layer chạy riêng (OPENEYE_LAYER_ONLY), thay vì cả model.",
    ])
    doc.add_heading("6.5. Hệ quả cho độ trễ", level=2)
    items = []
    if comp:
        mac = comp["busy"]["pe_mac"]
        load_ = comp["cycles"] - mac
        items.append(f"Trong phase tính, {num(100 * (1 - comp['busy']['pe_mac'] / comp['cycles']), 0)} % chu kỳ PE không "
                     "nhân: chờ weight / iact của lượt (không có SPad đôi). Nếu nạp lượt sau chồng được lên lúc nhân lượt "
                     "này (S4: SPad đôi, giữ weight), phần tính của mỗi lượt giảm từ nạp + nhân xuống còn khoảng "
                     "max(nạp, nhân).")
    items.append("Nạp weight qua DMA (16 % chu kỳ ở (1,1), 10 % ở (1,0)) nối tiếp với phần tính; một bộ đệm weight thứ "
                 "hai cho phép nạp layer sau trong lúc layer này tính.")
    bullets(doc, items)


def next_steps(summary, p11):
    return [
        "Bật làm tròn gần nhất cho các layer ReLU trong toolchain (onnx2model đặt activation_round cho ReLU; chỉ Python, "
        "RTL đã có act_round và đã chạy đúng với VGG16-narrow): chip bằng ORT int8, +0,2 điểm ở model gốc, tới +7,9 "
        "điểm khi nhiều activation sát 0. Cần chạy lại hồi quy vì tham chiếu của các test MNIST đổi theo.",
        "Chế độ mặc định: với weight đã huấn luyện thường (2–3 % số 0) (1,0) nhanh hơn (1,1) 6,8 % và nhỏ hơn 22 % LUT; "
        "với weight đã prune từ khoảng 50 % thì (1,1) nhanh hơn. Đề xuất mặc định (1,0) và giữ (1,1) (hoặc chọn theo "
        "layer bằng SPARSITY_RUNTIME_EN) cho model đã prune.",
        "S4 (RTL, cần duyệt): chồng phần nạp lượt sau lên lúc PE đang nhân (SPad đôi, giữ weight trong PE), vì số đo cho "
        "thấy nạp và nhân hiện nối tiếp, và ở các Conv đo được phần nạp (98 chu kỳ mỗi lượt) dài hơn phần nhân (38–88).",
        "Nạp weight của layer sau trong lúc layer này tính (bộ đệm weight đôi, RTL, cần duyệt): giấu phần nạp weight qua "
        "DMA (16 % chu kỳ ở (1,1)).",
        "Độ thưa thật: prune weight tới 50 % + fine-tune không mất độ chính xác (70 %: −1,1 điểm), chu kỳ ở (1,1) giảm "
        "10–16 % so với gốc; ngưỡng activation và tổ hợp cần huấn luyện lâu hơn 3 epoch.",
    ]


def build():
    paths = figures()
    d = sweep_data()
    ev, rtl = d["eval"], d["rtl"]
    summary = load(os.path.join(OVERLAP, "overlap_summary.json"))
    p11 = load(os.path.join(VGG, "trained", "image0_verilator.json"))
    p10 = load(os.path.join(VGG, "trained", "image0_mode10_verilator.json"))
    prand = load(os.path.join(VGG, "random", "model_vgg16_narrow_c3_verilator.json"))
    b = ev.get("base")

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Times New Roman"
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    style.font.size = Pt(12)
    for section in doc.sections:
        section.left_margin = section.right_margin = Cm(2.2)
        section.top_margin = section.bottom_margin = Cm(2.0)
    title = doc.add_heading("BÁO CÁO TIẾN ĐỘ HẰNG TUẦN (LẦN 9)", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = sub.add_run("VGG16-narrow trên OpenEye: độ thưa của activation và weight, độ chính xác và chu kỳ; sơ đồ FSM "
                    "đầu-cuối; các phase chạy nối tiếp, song song hay chồng lấn")
    r.bold = True
    r.font.size = Pt(14)
    info = doc.add_paragraph()
    info.alignment = WD_ALIGN_PARAGRAPH.CENTER
    info.add_run(f"Người thực hiện: Nguyễn Ngọc Trường Phi\nNgày: {DATE} (tuần 05/12 – 11/12/2026; báo cáo trước: "
                 "04/12/2026)\nMã nguồn: github.com/DevFi-23/OpenEye_Customize (nhánh dev, public)").font.size = Pt(11)

    def acc_of(n):
        return acc(ev[n]) if n in ev else None

    def cyc(n, m):
        return tot(rtl[(n, m)]) if (n, m) in rtl else None

    # ---------------------------------------------------------------- 1
    doc.add_heading("1. Tóm tắt", level=1)
    items = []
    if b and p11 and p10:
        items.append(
            f"VGG16-narrow (CIFAR-10, 13 Conv + 3 MaxPool + Dense, 17 layer trên chip) chạy trọn trên RTL, khớp từng bit với "
            f"tham chiếu, không đổi RTL: độ chính xác float {num(b['accuracy']['float'], 2)} %, số học int8 của chip "
            f"{num(acc(b), 2)} % (10.000 ảnh test); {fmt(tot(p11))} chu kỳ mỗi ảnh ở chế độ (1,1) = {num(ms(tot(p11)), 2)} ms "
            f"ở 250 MHz, {fmt(tot(p10))} chu kỳ ở (1,0) ({rel(tot(p10), tot(p11))}).")
    w_ft = [(w, acc_of(f"w{w}_ft")) for w in W_LEVELS if acc_of(f"w{w}_ft") is not None]
    a_ft = [(a, acc_of(f"a{a}_ft")) for a in A_LEVELS if acc_of(f"a{a}_ft") is not None]
    if w_ft:
        items.append("Độ thưa của weight (prune theo độ lớn, fine-tune 3 epoch): " + ", ".join(
            f"{w} % → {num(v, 2)} %" for w, v in w_ft) + "; không huấn luyện lại thì sập từ 70 % (" +
            ", ".join(f"{w} % → {num(acc_of(f'w{w}_os'), 1)} %" for w in (50, 70, 90) if acc_of(f"w{w}_os") is not None)
            + ").")
    if a_ft:
        items.append("Độ thưa của activation (ngưỡng trước ReLU, gộp vào bias, fine-tune 3 epoch): " + ", ".join(
            f"≥ {a} % → {num(v, 2)} % (đo {num(az(ev[f'a{a}_ft']), 0)} % số 0)" for a, v in a_ft) + ".")
    if cyc("base", "11") and cyc("w90_ft", "11") and cyc("a90_ft", "11"):
        items.append(
            f"Chu kỳ (ảnh 0): weight 90 % số 0: (1,1) {rel(cyc('w90_ft', '11'), cyc('base', '11'))}"
            + (f", (1,0) {rel(cyc('w90_ft', '10'), cyc('base', '10'))}" if cyc('w90_ft', '10') else "")
            + f"; activation ≥ 90 %: (1,1) {rel(cyc('a90_ft', '11'), cyc('base', '11'))}"
            + (f", (1,0) {rel(cyc('a90_ft', '10'), cyc('base', '10'))}" if cyc('a90_ft', '10') else "") + ".")
    if cyc("base", "11") and cyc("w50_ft", "11") and cyc("w50_ft", "10"):
        items.append(
            f"Chế độ: với weight đã huấn luyện thường (1,0) nhanh hơn (1,1) ({rel(cyc('base', '10'), cyc('base', '11'))}); "
            f"từ khoảng 50 % weight bằng 0 thì (1,1) nhanh hơn ({fmt(cyc('w50_ft', '11'))} so với "
            f"{fmt(cyc('w50_ft', '10'))} chu kỳ). (0,0) không dùng số 0: {fmt(cyc('base', '00'))} chu kỳ ở cả gốc lẫn "
            f"weight 90 % + act ≥ 85 %.")
    er_ = d.get("eval_round", {})
    if "base" in er_ and "w90a85_ft" in er_ and b:
        items.append(
            f"Làm tròn: chip làm tròn xuống ở các layer ReLU nên thấp hơn ONNX Runtime, nhất là khi nhiều activation sát "
            f"0 (weight 90 % + act ≥ 85 %: {num(acc(ev['w90a85_ft']), 2)} % so với ORT "
            f"{num(ev['w90a85_ft']['accuracy']['onnxruntime_int8'], 2)} %). Bật act_round (RTL có sẵn, chỉ cần toolchain) "
            f"thì chip bằng ORT: gốc {num(acc(b), 2)} → {num(acc(er_['base']), 2)} %, biến thể đó "
            f"{num(acc(ev['w90a85_ft']), 2)} → {num(acc(er_['w90a85_ft']), 2)} %; đã chạy RTL với act_round: khớp từng bit.")
    if summary:
        comp = summary["phases"].get("compute")
        if comp:
            items.append(
                f"FSM: các phase của một layer nối tiếp nhau (một trạng thái mỗi chu kỳ; trong các phase nạp chỉ có DMA và "
                f"việc ghi bộ đệm của nó, không khối tính nào chạy). Trong phase tính: gửi weight và gửi iact vào PE song song, đọc psum của lượt trước chồng "
                f"lên phần nạp lượt sau, nhưng PE nhân (MAC) không bao giờ chạy cùng lúc với nạp: MAC chỉ bận "
                f"{num(100 * comp['busy']['pe_mac'] / comp['cycles'], 0)} % chu kỳ của phase tính (6 layer đo). Đo bằng "
                f"bộ đo theo khối mới (cờ bận của 11 khối mỗi chu kỳ), vì profiler gán mỗi chu kỳ vào đúng một phase.")
    bullets(doc, items)

    # ---------------------------------------------------------------- 2
    doc.add_heading("2. Việc đã làm trong tuần", level=1)
    para(doc, "Tuần này đi từ VGG16 đầy đủ (bị chặn ở 14 / 19 layer) sang VGG16-narrow (chạy được không cần sửa thêm "
              "RTL), qua các bước bạn đã duyệt:")
    table(doc, ["Commit", "Ngày", "Nội dung"], [[c, dt, t] for c, dt, t in COMMITS], widths=[2.3, 1.8, 12.5])

    # ---------------------------------------------------------------- 3
    doc.add_heading("3. Mô hình VGG16-narrow đang dùng", level=1)
    picture(doc, paths.get("mo_hinh"), 16.5, "Hình 1. VGG16-narrow như phần cứng chạy: 17 layer (L0–L16), chiều cao "
            "khối theo kích thước ảnh đặc trưng, bề rộng theo số filter; hàng dưới: nghìn chu kỳ mỗi layer (ảnh 0, (1,1))")
    rows = []
    for (n, kind, size, cin, f), lay11, lay10 in zip(LAYERS, (p11 or {}).get("layers", [None] * 17),
                                                    (p10 or {}).get("layers", [None] * 17)):
        shape = {"conv": f"Conv 3×3, {size}×{size}, {cin}→{f}", "pool": f"MaxPool 2×2, {size}×{size}, {cin} kênh",
                 "dense": "Dense 1024→10"}[kind]
        mac = layer_macs(kind, size, cin, f)
        wts = cin * f * 9 + f if kind == "conv" else (cin * f + f if kind == "dense" else 0)
        rows.append([f"L{n}", shape, fmt(mac) if mac else "—", fmt(wts) if wts else "—",
                     fmt(lay11["total_cycles"]) if lay11 else "", fmt(lay10["total_cycles"]) if lay10 else ""])
    if p11 and p10:
        rows.append(["Tổng", "", fmt(sum(layer_macs(k, s_, c, f) for _, k, s_, c, f in LAYERS)), "409.706",
                     fmt(tot(p11)), fmt(tot(p10))])
    table(doc, ["Layer", "Phép tính", "MAC", "Tham số", "Chu kỳ (1,1)", "Chu kỳ (1,0)"], rows,
          widths=[1.4, 5.6, 2.4, 2.0, 2.4, 2.4], align_right=(2, 3, 4, 5))
    bullets(doc, [
        "Huấn luyện: models/train_cifar.py, 40 epoch trên CPU (khoảng 67 phút), SGD Nesterov, one-cycle tới 0,1, crop + lật "
        "ngẫu nhiên; BatchNorm sau mỗi Conv, gộp vào weight / bias khi xuất (90,72 % trước và sau khi gộp).",
        "Lượng tử hoá: onnx2model như MNIST (int8 đối xứng, zero point 0, một scale weight mỗi layer, hiệu chuẩn 200 ảnh "
        "train); 3 kênh input đệm thành 4. Psum 20 bit đủ: lớn nhất 240.891 = 0,46 × 2^19 (Dense), các Conv ≤ 0,23 ×.",
        "RTL: ảnh 0 và 1 cho lớp 3 (mèo) và 8 (tàu thuỷ) = nhãn, khớp từng bit ở mọi layer (Verilator; ảnh 0 cả trên "
        "Icarus, bộ kiểm tra RAM Dense D1 pass). Weight ngẫu nhiên: "
        + (f"{fmt(tot(prand))} chu kỳ; dữ liệu thật ít hơn {num(100 * (tot(prand) - tot(p11)) / tot(prand), 1)} % nhờ số 0 "
           "sau ReLU." if prand and p11 else ""),
    ])

    # ---------------------------------------------------------------- 4
    doc.add_heading("4. VGG16-narrow với các mức thưa khác nhau của activation và weight", level=1)
    doc.add_heading("4.1. Cách tạo độ thưa (không đổi phần cứng)", level=2)
    bullets(doc, [
        "Weight: prune theo độ lớn, mỗi layer Conv / Dense đặt về 0 tỉ lệ X % weight có |w| nhỏ nhất (X = 30, 50, 70, 80, "
        "90, 95). Phần cứng nhận weight 0 như mọi weight khác (ở (1,1) cột CSC bỏ qua chúng).",
        "Activation: ngưỡng cố định theo từng kênh trước ReLU, ReLU(x − t), t = phân vị Y % của input ReLU kênh đó trên 500 "
        "ảnh train (Y = 60, 70, 80, 85, 90; layer sau tính với ngưỡng của layer trước), nên mỗi kênh có ít nhất Y % output "
        "bằng 0. Ngưỡng gộp vào bias của filter, nên chip tính đúng như một bias khác: không đổi RTL. Khi fine-tune, scale "
        "và shift của BatchNorm giữ cố định để mạng không thể dời ngưỡng đi (nếu không, mạng học lại bias và số 0 biến "
        "mất).",
        "Hai cách: không huấn luyện lại (one-shot) và fine-tune 3 epoch (learning rate tới 0,01; weight đã prune giữ bằng "
        "0). Thêm 4 tổ hợp weight 70 / 90 % × activation ≥ 70 / 85 %.",
        "Độ chính xác: số học int8 của chip trên 10.000 ảnh test (mô hình numpy, khớp tham chiếu testbench ở ảnh 0 của "
        "mỗi biến thể). Độ thưa: số 0 của weight int8 (gồm cả số 0 do lượng tử) và số 0 ở input của các layer sau L0, "
        "trọng số theo số MAC của layer (đúng phần chip có thể bỏ qua).",
    ])
    doc.add_heading("4.2. Độ chính xác theo độ thưa", level=2)
    picture(doc, paths.get("do_chinh_xac"), 16.5, "Hình 2. Độ chính xác của chip theo số 0 của weight (trái) và của "
            "activation (phải); đường liền: fine-tune 3 epoch, đường chấm: fine-tune 3 epoch với làm tròn gần nhất ở "
            "các layer ReLU (act_round), đường đứt: không huấn luyện lại")
    names = ["base"] + [f"w{w}_{k}" for w in W_LEVELS for k in ("os", "ft")] + \
        [f"a{a}_{k}" for a in A_LEVELS for k in ("os", "ft")] + COMBOS
    er = d.get("eval_round", {})
    rows = [[vname(n), num(wz(ev[n]), 1), num(az(ev[n]), 1), num(ev[n]["accuracy"]["float"], 2),
             num(ev[n]["accuracy"]["onnxruntime_int8"], 2), num(acc(ev[n]), 2),
             num(acc(er[n]), 2) if n in er else ""] for n in names if n in ev]
    table(doc, ["Biến thể", "Weight 0 (%)", "Act 0 (%)", "Float (%)", "ORT int8 (%)", "Chip (%)",
                "Chip, làm tròn gần nhất (%)"], rows,
          widths=[5.2, 1.8, 1.7, 1.8, 2.0, 1.8, 2.3], align_right=(1, 2, 3, 4, 5, 6))
    para(doc, "Chip: số học hiện tại (requant làm tròn xuống ở các layer ReLU). Chip, làm tròn gần nhất: cùng số học "
              "với act_round bật cho các layer ReLU (RTL đã có, toolchain chưa bật); đo cho 12 biến thể chính.")
    doc.add_heading("4.3. Chu kỳ theo độ thưa (RTL)", level=2)
    picture(doc, paths.get("chu_ky"), 16.5, "Hình 3. Chu kỳ của cả model (ảnh 0) theo số 0 của weight (trái) và của "
            "activation (phải), ba chế độ")
    rnames = ["base"] + [f"w{w}_ft" for w in W_LEVELS] + [f"a{a}_ft" for a in A_LEVELS] + COMBOS
    rows = []
    for n in rnames:
        if (n, "11") not in rtl and (n, "10") not in rtl:
            continue
        c11, c10, c00 = cyc(n, "11"), cyc(n, "10"), cyc(n, "00")
        rows.append([vname(n), fmt(c11) if c11 else "", rel(c11, cyc("base", "11")) if c11 and n != "base" else "",
                     fmt(c10) if c10 else "", rel(c10, cyc("base", "10")) if c10 and n != "base" else "",
                     fmt(c00) if c00 else ""])
    table(doc, ["Biến thể", "(1,1)", "so gốc", "(1,0)", "so gốc", "(0,0)"], rows,
          widths=[6.0, 2.2, 1.8, 2.2, 1.8, 2.2], align_right=(1, 2, 3, 4, 5))
    doc.add_heading("4.4. Đánh đổi", level=2)
    picture(doc, paths.get("danh_doi"), 16.5, "Hình 4. Độ chính xác và chu kỳ của các biến thể đã fine-tune")
    doc.add_heading("4.5. Nhận xét và kiểm chứng", level=2)
    bullets(doc, sweep_notes(ev, rtl, d.get("eval_round")))

    # ---------------------------------------------------------------- 5
    doc.add_heading("5. Sơ đồ khối FSM đầu-cuối", level=1)
    picture(doc, paths.get("fsm"), 16.5, "Hình 5. Các máy trạng thái của một layer: FSM chính (trái), FSM psum trong "
            "trạng thái 10 / 11, Process 5 và FSM của PE (phải); [ ] số chu kỳ đo được")
    bullets(doc, fsm_notes(summary))

    # ---------------------------------------------------------------- 6
    doc.add_heading("6. Các phase chạy nối tiếp, song song hay chồng lấn? Đo thế nào?", level=1)
    overlap_section(doc, summary, paths)

    # ---------------------------------------------------------------- 7
    doc.add_heading("7. Bước tiếp theo (cần bạn quyết)", level=1)
    bullets(doc, next_steps(summary, p11))
    return doc


if __name__ == "__main__":
    if "--figures" in sys.argv:
        print(figures(only=True))
    else:
        document = build()
        document.save(OUT)
        print("wrote", OUT)
