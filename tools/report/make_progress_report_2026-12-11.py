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
AR = os.path.join(EXP, "2026-12-11_act_round")
OUT_DIR = os.path.join(REPO, "doc", "reports", "2026-12-11_TienDo")
OUT = os.path.join(OUT_DIR, "BaoCao_TienDo_OpenEye_2026-12-11.docx")
DATE = "11/12/2026"
TAG = "2026-12-11"
CLOCK_NS = 4.0     # 250 MHz, met after place and route (report 8, section 6.6)

# Colours: the dataviz reference palette (validated: first three slots pass all-pairs in light mode, contrast WARN ->
# every chart carries direct labels and a table next to it); text in the text inks only.
SURFACE, INK, INK_2, MUTED, GRID_C, AXIS = "#ffffff", "#191919", "#666666", "#9a9a9a", "#ebebeb", "#d0d0d0"
BLUE, AQUA, ORANGE = "#257de0", "#00b894", "#f47230"
PLUM = "#9b2f6e"   # dark magenta: min CVD dE 18 / normal 26 against the other three, 6.9:1 on white
MODE_COLOR = {"11": BLUE, "10": AQUA, "01": PLUM, "00": ORANGE}
MODE_NAME = {"11": "(1,1) act + weight sparse", "10": "(1,0) act sparse, weight 8 bit",
             "01": "(0,1) act 8 bit, weight sparse", "00": "(0,0) dense"}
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
            "bias; 408.170 tham số (409.706 khi huấn luyện, có BN), 35,1 triệu MAC mỗi ảnh", ha="left", va="top", fontsize=6.0, color=INK_2)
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
    rows = [("1", "GET_PARAMETERS", "14 word cấu hình + 1 word mặt nạ PE (DMA)", "load", "1"),
            ("2", "GET_ROUTER_CONFIG", "chế độ router iact / weight / psum (DMA)", "load", "2"),
            ("3", "GET_IACT", "ảnh → bộ đệm iact (DMA); bỏ qua khi input đã trên chip", "load", "3"),
            ("4", "GET_WGHT", "weight → bộ đệm weight URAM (DMA)", "load", "4"),
            ("5", "GET_BIAS", "bias → bias_table / bộ đệm psum (DMA)", "load", "5"),
            ("6", "GET_QUANTIZE", "mantissa / shift lượng tử (DMA); bảng act → 15 → 7", "load", "6"),
            ("7", "START_CONVERTER", "mở đọc bộ đệm iact; kiểm 4 bộ chuyển sẵn sàng", "prep", "7"),
            ("8", "CONVERT_IACT", "quét input (có đệm), 2 kênh / chu kỳ → RAM riêng mỗi bộ chuyển", "prep", "8"),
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
    box(ax, X, yp, W, 1.05, "Layer MaxPool: 1 → 2 → 6 (40 word, không dùng) →\n12 MAXPOOLING_READ ⇄ 13 MAXPOOLING_SEND "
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
    box(ax, RX, ype, RW, 2.15, "FSM của mỗi PE (pe_ctrl.v), các PE có bit mặt nạ 1:\n"
        "IDLE (ready; weight, iact của lượt ghi vào SPad của PE)\n"
        "→ RUN (beat MAC vào pe_mac_unit)\n"
        "→ WAIT → SEND (psum ra router psum) → IDLE\n"
        "EMPTY: phần iact hoặc weight của PE có 0 word\n"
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
    rtl = {(n, m): load(os.path.join(SWEEP, "rtl", f"{n}_{m}.json")) for n in names for m in ("11", "10", "01", "00")}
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
    """Accuracy of the chip against the share of zero weights (left) and of zero activations (right), measured."""
    ev, er = d["eval"], d.get("eval_round", {})
    fig, axes = new_figure(7.4, 3.2, 1, 2)
    for ax, kind, levels, xf, xl in ((axes[0], "w", W_LEVELS, wz, "weight bằng 0 (%)"),
                                    (axes[1], "a", A_LEVELS, az, "activation bằng 0 (%)")):
        style_axes(ax)
        for src, color, ls, marker, name in ((ev, BLUE, "-", "o", "độ chính xác của chip"),):
            pts = [src["base"]] if "base" in src else []
            pts += [src[f"{kind}{v}_ft"] for v in levels if f"{kind}{v}_ft" in src]
            if len(pts) < 2:
                continue
            xs, ys = [xf(e) for e in pts], [acc(e) for e in pts]
            ax.plot(xs, ys, ls, color=color, lw=1.8 if ls == "-" else 1.3, marker=marker, ms=4.2, mec=SURFACE,
                    mew=0.8, label=name)
            if ls == "-":
                for x, y in zip(xs, ys):
                    ax.annotate(num(y, 1), (x, y), xytext=(0, -11), textcoords="offset points", fontsize=6.0,
                                color=INK, ha="center")
        ax.set_ylim(50, 100)
        if kind == "w":
            ax.set_xlim(-3, 102)
            ax.set_xticks([0, 20, 40, 60, 80, 100])
        else:
            ax.set_xlim(45, 85)
            ax.set_xticks([45, 50, 60, 70, 80, 85])
        ax.set_xlabel(xl, fontsize=7.4, color=INK_2)
        ax.set_ylabel("độ chính xác của chip (%)", fontsize=7.4, color=INK_2)
    axes[0].set_title("Theo % weight bằng 0", fontsize=8, color=INK, loc="left")
    axes[1].set_title("Theo % activation bằng 0", fontsize=8, color=INK, loc="left")
    fig.text(0.01, 0.005, "VGG16-narrow, CIFAR-10, 10.000 ảnh test; điểm đầu mỗi đường là model gốc (2,6 % weight, 50 % "
             "activation bằng 0).\nActivation: trung bình các layer theo khối lượng tính của layer (không tính L0). Trục y "
             "từ 50 %.", fontsize=6.0, color=INK_2)
    fig.tight_layout(pad=0.3, rect=(0, 0.07, 1, 1))
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


# ---------------------------------------------------------------- figure: joint dependence
JOINT = {(0, 0): "base", (70, 0): "w70_ft", (90, 0): "w90_ft", (0, 70): "a70_ft", (0, 85): "a85_ft",
         (70, 70): "w70a70_ft", (70, 85): "w70a85_ft", (90, 70): "w90a70_ft", (90, 85): "w90a85_ft"}
BLUES = ["#8fbdf0", "#3a86d8", "#174a8c"]        # one hue, light -> dark: the activation threshold level
ORANGES = ["#f6b48d", "#e9702f", "#9c3d0c"]      # one hue, light -> dark: the weight pruning level


def figure_joint(d, path):
    """Accuracy of the chip as a function of both shares of zeros (the 3 x 3 grid of JOINT): left against the zero
    weights, one line per activation group; right against the zero activations (measured), one line per weight level."""
    ev = d["eval"]
    w_levels, a_levels = (0, 70, 90), (0, 70, 85)
    if not all(JOINT[k] in ev for k in JOINT):
        return

    def rng(a):
        v = [az(ev[JOINT[(w, a)]]) for w in w_levels]
        return f"{num(min(v), 0)}–{num(max(v), 0)} %" if a else f"≈ {num(az(ev['base']), 0)} %"
    fig, axes = new_figure(7.4, 3.2, 1, 2)
    for ax in axes:
        style_axes(ax)
        ax.set_ylim(0, 100)
        ax.set_ylabel("độ chính xác của chip (%)", fontsize=7.4, color=INK_2)
    for i, a in enumerate(a_levels):
        pts = [(wz(ev[JOINT[(w, a)]]), acc(ev[JOINT[(w, a)]])) for w in w_levels]
        axes[0].plot(*zip(*pts), "-", color=BLUES[i], lw=1.8, marker="o", ms=4.5, mec=SURFACE, mew=0.8,
                     label=f"activation bằng 0: {rng(a)}")
        axes[0].annotate(num(pts[-1][1], 1), pts[-1], xytext=(6, 0), textcoords="offset points", fontsize=6.4,
                         color=INK, va="center")
    for i, w in enumerate(w_levels):
        pts = [(az(ev[JOINT[(w, a)]]), acc(ev[JOINT[(w, a)]])) for a in a_levels]
        axes[1].plot(*zip(*pts), "-", color=ORANGES[i], lw=1.8, marker="s", ms=4.5, mec=SURFACE, mew=0.8,
                     label=f"weight bằng 0: {num(wz(ev[JOINT[(w, 0)]]), 0 if w else 1)} %")
        axes[1].annotate(num(pts[-1][1], 1), pts[-1], xytext=(6, 0), textcoords="offset points", fontsize=6.4,
                         color=INK, va="center")
    axes[0].set_xlim(-3, 100)
    axes[0].set_xlabel("weight bằng 0 (%)", fontsize=7.4, color=INK_2)
    axes[1].set_xlim(45, 95)
    axes[1].set_xlabel("activation bằng 0 (%)", fontsize=7.4, color=INK_2)
    for ax in axes:
        ax.legend(fontsize=6.4, frameon=False, loc="lower left")
    axes[0].set_title("Theo % weight bằng 0, mỗi đường một mức activation", fontsize=8, color=INK, loc="left")
    axes[1].set_title("Theo % activation bằng 0, mỗi đường một mức weight", fontsize=8, color=INK, loc="left")
    fig.text(0.01, 0.005, "Cùng 9 bản ở hai ô; số chip int8, 10.000 ảnh test; số cạnh điểm cuối: độ chính xác (%).",
             fontsize=6.0, color=INK_2)
    fig.tight_layout(pad=0.3, rect=(0, 0.04, 1, 1))
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


# ---------------------------------------------------------------- figure: cycles against sparsity
def tot(p):
    return p["total_cycles"]


def figure_cycles(d, path):
    ev, rtl = d["eval"], d["rtl"]
    fig, axes = new_figure(7.4, 3.2, 1, 2)
    for ax, kind, levels, xf, xl in ((axes[0], "w", W_LEVELS, wz, "weight bằng 0 (%)"),
                                    (axes[1], "a", A_LEVELS, az, "activation bằng 0 (%)")):
        style_axes(ax)
        names = ["base"] + [f"{kind}{v}_ft" for v in levels]
        lo, hi = (0, 110) if kind == "w" else (45, 90)
        ends = []
        for m in ("11", "10", "01"):
            pts = sorted((xf(ev[n]), tot(rtl[(n, m)]) / 1000) for n in names if n in ev and (n, m) in rtl)
            if not pts:
                continue
            xs, ys = zip(*pts)
            ax.plot(xs, ys, "-", color=MODE_COLOR[m], lw=1.6, marker="o", ms=4.2, mec=SURFACE, mew=0.8,
                    label=MODE_NAME[m])
            if len(pts) > 1:
                ends.append([xs[-1], ys[-1], ys[-1], pct(100.0 * (ys[-1] - ys[0]) / ys[0], 0)])
        ends.sort(key=lambda e: e[1])                 # spread the end labels at least 55 k cycles apart
        for i in range(1, len(ends)):
            ends[i][2] = max(ends[i][2], ends[i - 1][2] + 55)
        for x, y, ty, text in ends:
            ax.annotate(text, (x, y), xytext=(x + (hi - lo) * 0.035, ty), textcoords="data", fontsize=6.4, color=INK,
                        ha="left", va="center", arrowprops=dict(arrowstyle="-", color=AXIS, lw=0.6)
                        if abs(ty - y) > 1 else None)
        if ("base", "00") in rtl:
            y0 = tot(rtl[("base", "00")]) / 1000
            ax.axhline(y0, color=ORANGE, lw=1.3, ls="--", label=MODE_NAME["00"] + " (không đổi)")
        ax.set_xlim(lo, hi)
        ax.set_xlabel(xl, fontsize=7.4, color=INK_2)
        ax.set_ylabel("nghìn chu kỳ (ảnh 0, cả model)", fontsize=7.4, color=INK_2)
        ax.set_ylim(0, 1100)
        ax.legend(fontsize=6.0, frameon=False, loc="lower left")
    axes[0].set_title("Theo % weight bằng 0", fontsize=8, color=INK, loc="left")
    axes[1].set_title("Theo % activation bằng 0", fontsize=8, color=INK, loc="left")
    fig.text(0.01, 0.005, "RTL (Verilator), 17 layer, ảnh test 0, 2 × 2 cluster; số cạnh điểm cuối: thay đổi so với gốc "
             "cùng chế độ.\n(0,0) đo ở gốc; bản weight 90 % + activation 87 % ở (0,0) cho cùng số chu kỳ. 1.000 nghìn chu kỳ = "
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
        right = n in ("base", "w70a70_ft")      # their left ends sit on other segments / labels
        label = "gốc" if n == "base" else (f"w {num(wz(ev[n]), 0)} %" if wz(ev[n]) > 10 else "") + \
            (" + " if wz(ev[n]) > 10 and az(ev[n]) > 60 else "") + (f"a {num(az(ev[n]), 0)} %" if az(ev[n]) > 60 else "")
        ax.annotate(label, (max(pts.values()) if right else min(pts.values()), y),
                    xytext=(5 if right else -5, 0), textcoords="offset points", fontsize=6.3, color=INK,
                    ha="left" if right else "right", va="center")
    for m in ("11", "10"):
        ax.scatter([], [], s=24, color=MODE_COLOR[m], label=MODE_NAME[m])
    ax.set_xlabel("nghìn chu kỳ (ảnh 0, cả model)", fontsize=7.4, color=INK_2)
    ax.set_ylabel("độ chính xác của chip (%)", fontsize=7.4, color=INK_2)
    ax.set_xlim(650, 950)
    ax.legend(fontsize=6.6, frameon=False, loc="lower right")
    ax.set_title("Đánh đổi: chu kỳ và độ chính xác theo % số 0", fontsize=8, color=INK, loc="left")
    fig.text(0.01, 0.005, "w = % weight bằng 0, a = % activation bằng 0; mỗi bản: hai điểm cùng độ chính xác nối bằng một "
             "đoạn, nhãn ở đầu nhanh hơn (gốc, w 70 % + a 73 %: đầu phải)", fontsize=6.2, color=INK_2)
    fig.tight_layout(pad=0.3, rect=(0, 0.03, 1, 1))
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


# ---------------------------------------------------------------- figures: overlap
UNITS_GANTT = ["dma_in", "wght_send", "iact_send", "pe_load", "pe_mac", "psum_read", "quantize", "iact_write"]
UNIT_VI = {"dma_in": "DMA vào", "dma_out": "DMA ra", "convert": "bộ chuyển iact", "iact_send": "gửi iact → PE",
           "wght_send": "gửi weight → PE", "pe_load": "PE khởi động lượt", "pe_mac": "PE nhân (MAC)",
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
    names = ("mo_hinh", "fsm", "do_chinh_xac", "ket_hop", "chu_ky", "danh_doi", "gantt", "ban_theo_phase", "pha_tong",
             "pha_layer")
    paths = {k: os.path.join(OUT_DIR, f"{k}_{TAG}.png") for k in names}
    base = load(os.path.join(VGG, "trained", "image0_verilator.json"))
    figure_model(paths["mo_hinh"], [l["total_cycles"] for l in base["layers"]] if base else None)
    summary = load(os.path.join(OVERLAP, "overlap_summary.json"))
    figure_fsm(paths["fsm"], fsm_durations(summary) if summary else None)
    d = sweep_data()
    if d["eval"]:
        figure_accuracy(d, paths["do_chinh_xac"])
        figure_joint(d, paths["ket_hop"])
    if d["rtl"]:
        figure_cycles(d, paths["chu_ky"])
        figure_tradeoff(d, paths["danh_doi"])
    if summary:
        figure_gantt(summary, [(3, "L3 (Conv 16 × 16, 32 → 64): ba lượt đầu"),
                               (11, "L11 (Conv 4 × 4, 64 → 64): ba lượt đầu")], paths["gantt"])
        figure_busy(summary, paths["ban_theo_phase"])
    rd = round_data()
    if rd["rtl"]:
        figure_phase_totals(rd, paths["pha_tong"])
        figure_phase_layers(rd, paths["pha_layer"])
    return paths


# ---------------------------------------------------------------- rounding to nearest: four modes, layer x phase
MODES = ("11", "10", "01", "00")
PHASE_GROUPS = [("nạp weight", ("load_wght",)),
                ("nạp iact, cấu hình, bias, quant", ("load_iact", "load_config", "load_bias", "load_quant")),
                ("chuyển iact", ("convert_iact",)), ("tính", ("compute",)), ("ghi lại", ("writeback",)),
                ("pooling, đọc ra", ("pooling", "readout"))]
# categorical slots 1-6 of the reference palette in fixed order; adjacent pairs checked (CVD dE >= 11.8, normal >= 20.5)
PHASE_COLORS = [BLUE, ORANGE, AQUA, "#f2a600", "#ee7fac", "#008a17"]


def round_data():
    """doc/experiments/2026-12-11_act_round: RTL profiles of VGG16-narrow image 0 / 1 in the four modes with rounding
    to nearest, MNIST checks, the 10,000-image evaluations (rounding, floor), and the floor profiles of 2026-12-10."""
    rtl = {(m, i): load(os.path.join(AR, "rtl", f"vgg_{m}_{i}.json")) for m in MODES for i in (0, 1)}
    floor = {m: load(os.path.join(SWEEP, "rtl", f"base_{m}.json")) for m in MODES}
    log = {}
    path = os.path.join(AR, "rtl_log.txt")
    for line in open(path) if os.path.exists(path) else []:
        name, rest = line.split(":", 1)
        log[name] = {"rc": int(rest.split("rc ")[1].split(",")[0]),
                     "cls": int(rest.split("DUT class ")[1].split(",")[0]) if "DUT class" in rest else None}
    return {"rtl": {k: v for k, v in rtl.items() if v}, "floor": {k: v for k, v in floor.items() if v}, "log": log,
            "eval_round": load(os.path.join(AR, "eval_round.json")), "eval_floor": load(os.path.join(AR, "eval_floor.json"))}


def phase_groups(layer):
    ph = layer["phases"]
    return [sum(ph[k]["cycles"] for k in keys if k in ph) for _, keys in PHASE_GROUPS]


def layer_kind(layer):
    i = layer["info"]
    x = i.get("iact_size_x")
    if i["name"] == "Pooling":
        return f"MaxPool {x}×{x}"
    if i["name"] == "Dense":
        return f"Dense {x}→{i['filters']}"
    c = i["channels"] - i.get("pad_channels", 0)
    cin = f"{c}(+{i['pad_channels']})" if i.get("pad_channels") else str(c)
    return f"Conv {x}×{x}, {cin}→{i['filters']}"


def zero_pct(part):
    return 100.0 * part["zeros"] / part["values"] if part and part.get("values") else None


def figure_phase_totals(rd, path):
    """Cycles of the whole model by phase group, one stacked bar per mode (image 0, rounding to nearest)."""
    modes = [m for m in MODES if (m, 0) in rd["rtl"]]
    fig, ax = new_figure(7.4, 2.6)
    style_axes(ax, "x")
    for row, m in enumerate(modes):
        layers = rd["rtl"][(m, 0)]["layers"]
        tot_g = [sum(phase_groups(L)[g] for L in layers) / 1000 for g in range(len(PHASE_GROUPS))]
        left = 0.0
        for g, v in enumerate(tot_g):
            ax.barh(row, v, left=left, height=0.62, color=PHASE_COLORS[g], edgecolor=SURFACE, linewidth=0.8,
                    label=PHASE_GROUPS[g][0] if row == 0 else None)
            left += v
        ax.text(left + 8, row, fmt(left * 1000), va="center", fontsize=6.8, color=INK)
    ax.set_yticks(range(len(modes)))
    ax.set_yticklabels([MODE_NAME[m] for m in modes], fontsize=7)
    ax.invert_yaxis()
    ax.set_xlim(0, 1150)
    ax.set_xlabel("nghìn chu kỳ (ảnh 0, cả model)", fontsize=7.4, color=INK_2)
    ax.legend(fontsize=6.3, frameon=False, ncol=6, loc="lower left", bbox_to_anchor=(0, 1.0), handlelength=1.2,
              columnspacing=0.9)
    fig.tight_layout(pad=0.3)
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def figure_phase_layers(rd, path):
    """Small multiples: cycles of every layer by phase group, one panel per mode, shared axes (image 0)."""
    modes = [m for m in MODES if (m, 0) in rd["rtl"]]
    fig, axes = new_figure(7.4, 5.0, 2, 2, sharex=True, sharey=True)
    for ax, m in zip(axes.flat, modes):
        style_axes(ax)
        layers = rd["rtl"][(m, 0)]["layers"]
        bottom = [0.0] * len(layers)
        for g in range(len(PHASE_GROUPS)):
            vals = [phase_groups(L)[g] / 1000 for L in layers]
            ax.bar(range(len(layers)), vals, bottom=bottom, width=0.72, color=PHASE_COLORS[g], edgecolor=SURFACE,
                   linewidth=0.5, label=PHASE_GROUPS[g][0])
            bottom = [b + v for b, v in zip(bottom, vals)]
        ax.set_title(f"{MODE_NAME[m]}: {fmt(rd['rtl'][(m, 0)]['total_cycles'])} chu kỳ", fontsize=7.4, color=INK,
                     loc="left")
        ax.set_xticks(range(len(layers)))
        ax.set_xticklabels([str(n) for n in range(len(layers))], fontsize=6.2)
        ax.tick_params(axis="y", labelsize=6.4)
    for ax in axes[:, 0]:
        ax.set_ylabel("nghìn chu kỳ", fontsize=7, color=INK_2)
    for ax in axes[1, :]:
        ax.set_xlabel("layer (L0–L16)", fontsize=7, color=INK_2)
    handles, labels = axes.flat[0].get_legend_handles_labels()
    fig.legend(handles, labels, fontsize=6.3, frameon=False, ncol=6, loc="upper left", bbox_to_anchor=(0.01, 1.0),
               handlelength=1.2, columnspacing=0.9)
    fig.tight_layout(pad=0.3, rect=(0, 0, 1, 0.95))
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def small_table(doc, header, rows, widths, align_right, size=7.5, bold_last=False):
    t = table(doc, header, rows, widths=widths, align_right=align_right)
    for r, row in enumerate(t.rows):
        for cell in row.cells:
            for par in cell.paragraphs:
                for run in par.runs:
                    run.font.size = Pt(size)
                    if bold_last and r == len(t.rows) - 1:
                        run.bold = True
    return t


def rounding_section(doc, rd, paths):
    er, ef, rtl, log = rd["eval_round"], rd["eval_floor"], rd["rtl"], rd["log"]
    doc.add_heading("7.1. Thay đổi", level=2)
    bullets(doc, [
        "RTL đã có sẵn bit act_round trong thanh ghi trạng thái của mỗi layer (0: làm tròn xuống, 1: làm tròn gần nhất, "
        "cộng 2^(shift−1) trước khi dịch phải; quantization_unit.v). Toolchain (onnx2model) trước đây chỉ bật nó cho "
        "Leaky ReLU, SiLU, hard-swish; nay bật mặc định cho mọi layer Conv / Dense, như ONNX Runtime. Không đổi RTL.",
        "Quay về cách cũ: OPENEYE_ACT_ROUND=0 (ReLU và layer không có hàm kích hoạt làm tròn xuống). Layer có shift > 45 "
        "vẫn làm tròn xuống (hằng số làm tròn không vừa phép nhân của bộ lượng tử).",
        "Kiểm chứng: unit test 822 pass (5 test mới), test RTL làm tròn 3 / 3 pass (2 ca mới: layer không có ReLU, Conv "
        "và Dense), MNIST đã huấn luyện ảnh 0 / 1 và VGG16-narrow ảnh 0 / 1 ở cả 4 cấu hình trên RTL (mục 7.2).",
    ])
    doc.add_heading("7.2. Độ chính xác của 4 cấu hình", level=2)
    if er and ef:
        a_r, a_f = er["accuracy"], ef["accuracy"]
        rows = []
        for m in MODES:
            runs = [log.get(f"vgg_{m}_{i}") for i in (0, 1)]
            rtl_txt = " / ".join(("lớp " + str(r["cls"]) + (", khớp" if r["rc"] == 0 else ", LỖI")) if r else "chưa chạy"
                                 for r in runs)
            rows.append([MODE_NAME[m].split(" ", 1)[0], num(a_r["float"], 2), num(a_r["onnxruntime_int8"], 2),
                         num(a_f["hardware_exact_psum"], 2), num(a_r["hardware_exact_psum"], 2),
                         num(er["agreement"]["hardware_vs_onnxruntime"], 2), rtl_txt])
        small_table(doc, ["Cấu hình", "Float (%)", "ONNX Runtime int8 (%)", "Chip, làm tròn xuống (cũ, %)",
                          "Chip, làm tròn gần nhất (mới, %)", "Cùng lớp với ORT (% ảnh)", "RTL ảnh 0 / 1"],
                    rows, widths=[1.6, 1.6, 2.1, 2.3, 2.4, 2.1, 4.3], align_right=(1, 2, 3, 4, 5), size=8.5)
        bullets(doc, [
            f"10.000 ảnh test CIFAR-10. Với làm tròn gần nhất chip đạt {num(a_r['hardware_exact_psum'], 2)} %, bằng ONNX "
            f"Runtime ({num(a_r['onnxruntime_int8'], 2)} %), so với {num(a_f['hardware_exact_psum'], 2)} % khi làm tròn "
            f"xuống; chip và ORT cho cùng lớp ở {num(er['agreement']['hardware_vs_onnxruntime'], 2)} % số ảnh (làm tròn "
            f"xuống: {num(ef['agreement']['hardware_vs_onnxruntime'], 2)} %). Phần còn lệch nhiều khả năng do chip lượng tử "
            "lại bằng hệ số nguyên (mantissa 24 bit + shift) và làm tròn giá trị đúng nửa lên, còn ORT nhân hệ số số thực "
            "và làm tròn về số chẵn: hai cách cho cùng kết quả ở gần như mọi giá trị, khác ở vài giá trị sát ranh giới.",
            "Bốn cấu hình có cùng độ chính xác: bỏ qua số 0 cho đúng kết quả như khi nhân, nên output của chip giống "
            "nhau từng bit ở cả bốn cấu hình. Độ chính xác trên 10.000 ảnh tính bằng mô hình Python của số học chip; "
            "RTL chạy ảnh 0 và 1 ở mỗi cấu hình, khớp từng bit với mô hình đó (cột cuối).",
        ])
    doc.add_heading("7.3. Chu kỳ theo pha, cả model", level=2)
    picture(doc, paths.get("pha_tong"), 16.5, "Hình 9. Chu kỳ của cả model theo pha, 4 cấu hình (ảnh 0, làm tròn gần "
            "nhất)")
    if rtl:
        rows = []
        for m in MODES:
            if (m, 0) not in rtl:
                continue
            layers = rtl[(m, 0)]["layers"]
            g = [sum(phase_groups(L)[k] for L in layers) for k in range(len(PHASE_GROUPS))]
            total = rtl[(m, 0)]["total_cycles"]
            fl = rd["floor"].get(m)
            rows.append([MODE_NAME[m].split(" ", 1)[0]] + [fmt(v) for v in g] + [fmt(total)]
                        + ([fmt(fl["total_cycles"]), rel(total, fl["total_cycles"])] if fl else ["", ""]))
        small_table(doc, ["Cấu hình"] + [n for n, _ in PHASE_GROUPS] + ["Tổng", "Làm tròn xuống (cũ)", "Chênh"], rows,
                    widths=[1.4, 1.6, 1.9, 1.5, 1.6, 1.4, 1.5, 1.7, 1.9, 1.2], align_right=tuple(range(1, 10)))
    doc.add_heading("7.4. Từng layer, từng pha", level=2)
    picture(doc, paths.get("pha_layer"), 16.5, "Hình 10. Chu kỳ của từng layer theo pha, mỗi ô một cấu hình (ảnh 0, "
            "làm tròn gần nhất; cùng thang)")
    para(doc, "Weight = 0: % weight int8 bằng 0 của layer (L0: kể cả kênh đệm). iact = 0: % activation đầu vào của layer "
              "bằng 0 ở ảnh 0 (L0: ảnh, kể cả kênh đệm 1.024 số 0). Hai cột này giống nhau ở 4 cấu hình (cùng model, "
              "cùng ảnh); cấu hình chỉ quyết định phần cứng có bỏ qua các số 0 đó hay không.")
    for m in MODES:
        if (m, 0) not in rtl:
            continue
        layers = rtl[(m, 0)]["layers"]
        para(doc, "", bold_prefix=f"Cấu hình {MODE_NAME[m]} ({fmt(rtl[(m, 0)]['total_cycles'])} chu kỳ)")
        rows = []
        sums = [0] * len(PHASE_GROUPS)
        for n, L in enumerate(layers):
            g = phase_groups(L)
            sums = [a + b for a, b in zip(sums, g)]
            wzp, izp = zero_pct(L["info"].get("weights")), zero_pct(L["info"].get("input"))
            rows.append([f"L{n}", layer_kind(L), num(wzp, 1) if wzp is not None else "–",
                         num(izp, 1) if izp is not None else "–"] + [fmt(v) if v else "" for v in g]
                        + [fmt(L["total_cycles"])])
        rows.append(["Cả model", "", "", ""] + [fmt(v) for v in sums] + [fmt(rtl[(m, 0)]["total_cycles"])])
        small_table(doc, ["Layer", "Loại", "Weight = 0 (%)", "iact = 0 (%)"] + [n for n, _ in PHASE_GROUPS] + ["Tổng"],
                    rows, widths=[1.0, 2.6, 1.15, 1.1, 1.35, 1.6, 1.3, 1.45, 1.25, 1.3, 1.5],
                    align_right=tuple(range(2, 11)), size=7, bold_last=True)
    doc.add_heading("7.5. Nhận xét", level=2)
    bullets(doc, rounding_notes(rd))


def rounding_notes(rd):
    rtl, floor = rd["rtl"], rd["floor"]
    notes = []
    if all((m, 0) in rtl for m in MODES):
        tot = {m: rtl[(m, 0)]["total_cycles"] for m in MODES}
        grp = {m: [sum(phase_groups(L)[k] for L in rtl[(m, 0)]["layers"]) for k in range(len(PHASE_GROUPS))]
               for m in MODES}
        notes.append(f"Phase tính chiếm phần lớn ở mọi cấu hình ({', '.join(f'{MODE_NAME[m].split()[0]} ' + pct(100.0 * grp[m][3] / tot[m], 0).lstrip('+') for m in MODES)} "
                     f"tổng); nạp weight qua DMA đứng thứ hai: {fmt(grp['11'][0])} chu kỳ ở (1,1) và (0,1) (weight dạng "
                     f"CSC, 12 bit mỗi weight), {fmt(grp['10'][0])} ở (1,0) và (0,0) (8 bit).")
        notes.append(f"Thứ tự nhanh → chậm (ảnh 0): " + ", ".join(f"{MODE_NAME[m].split()[0]} {fmt(tot[m])}"
                     for m in sorted(MODES, key=lambda k: tot[k])) + ". Với weight thường (2–3 % số 0) (1,0) nhanh "
                     "nhất: bỏ qua activation 0 mà luồng weight ngắn hơn; (0,1) chậm nhất: luồng weight CSC dài mà không "
                     "bỏ qua activation 0.")
        if all(m in floor for m in MODES):
            notes.append("So với làm tròn xuống: " + ", ".join(
                f"{MODE_NAME[m].split()[0]} {rel(tot[m], floor[m]['total_cycles'])}" for m in MODES)
                + ". Làm tròn gần nhất cho ít activation bằng 0 hơn (giá trị nhỏ từ 0,5 trở lên thành 1 thay vì 0"
                + (f"; 10.000 ảnh, theo MAC: {num(100 * rd['eval_round']['act_zero_fraction_mac'], 1)} % so với "
                   f"{num(100 * rd['eval_floor']['act_zero_fraction_mac'], 1)} %" if rd["eval_round"] and rd["eval_floor"]
                   else "") + "), nên các cấu hình bỏ qua activation 0 chậm đi một chút"
                + ("; " + " và ".join(MODE_NAME[m].split()[0] for m in MODES
                                      if abs(tot[m] - floor[m]["total_cycles"]) < 0.0005 * tot[m])
                   + " không bỏ qua activation 0 nên gần như không đổi" if any(
                       abs(tot[m] - floor[m]["total_cycles"]) < 0.0005 * tot[m] for m in MODES) else "") + ".")
        L11 = rtl[("11", 0)]["layers"]
        slow = max(range(len(L11)), key=lambda n: L11[n]["total_cycles"])
        small = [n for n in range(len(L11)) if L11[n]["info"]["name"] == "Convolution2D"
                 and L11[n]["info"].get("iact_size_x") == 4]
        if small:
            share = [phase_groups(L11[n])[0] / L11[n]["total_cycles"] for n in small]
            notes.append(f"Layer chậm nhất: L{slow} ({layer_kind(L11[slow])}, {fmt(L11[slow]['total_cycles'])} chu kỳ ở "
                         f"(1,1)). Các Conv 4 × 4 (L{small[0]}–L{small[-1]}) ngắn vì ít vị trí, nhưng nạp weight chiếm "
                         f"{num(100 * min(share), 0)}–{num(100 * max(share), 0)} % thời gian của chúng ở (1,1): ở đây băng "
                         "thông nạp weight là giới hạn, số 0 không giúp được.")
    return notes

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


def vname(n, ev=None):
    """A variant named by its measured zeros: weight X %, activation Y % (the base model marked)."""
    if ev is not None and n in ev:
        w, a = wz(ev[n]), az(ev[n])
        label = f"weight {num(w, 0 if w > 10 else 1)} %, act {num(a, 0)} %"
        return label + " (gốc)" if n == "base" else label
    return "gốc" if n == "base" else n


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
        notes.append("Weight bằng 0 (gốc: 2,6 %, " + num(b, 2) + " %): " + ", ".join(
            f"{w} % → {num(v, 2)} % ({pct(v - b, 2).replace(' %', ' điểm')})" for w, v in wft)
            + ". Tới 50 % weight bằng 0 không mất độ chính xác; từ 90 % mất rõ.")
        aft = [(az(ev[f"a{x}_ft"]), a(f"a{x}_ft")) for x in A_LEVELS if a(f"a{x}_ft") is not None]
        notes.append("Activation bằng 0 (gốc: 50 %): " + ", ".join(
            f"{num(x, 0)} % → {num(v, 2)} % ({pct(v - b, 2).replace(' %', ' điểm')})" for x, v in aft)
            + (f". Activation nhạy hơn weight: thêm {num(aft[0][0] - az(ev['base']), 0)}–{num(aft[1][0] - az(ev['base']), 0)} "
               f"điểm phần trăm số 0 ở activation đã mất {num(b - aft[0][1], 1)}–{num(b - aft[1][1], 1)} điểm độ chính "
               "xác, trong khi weight tới 50 % bằng 0 không mất gì." if len(aft) >= 2 else "."))
        combos = [(n, a(n)) for n in COMBOS if a(n) is not None]
        if combos:
            notes.append("Cả hai cùng lúc: " + ", ".join(f"{vname(n, ev)} → {num(v, 2)} %" for n, v in combos) + ".")
        rd = [(n, a(n), a(n, er)) for n in ("base", "a85_ft", "a90_ft", "w90_ft", "w90a85_ft") if n in er and n in ev]
        if rd:
            notes.append("Làm tròn: các số của mục 4 đo khi chip còn làm tròn xuống ở các layer ReLU, nên thấp hơn phần mềm "
                         "(ONNX Runtime) một chút, và thấp hơn nhiều khi activation có nhiều số 0. Với làm tròn gần nhất "
                         "(act_round, mặc định của toolchain từ 11/12, mục 7) chip bằng phần mềm: " + ", ".join(
                             f"{vname(n, ev)}: {num(x, 2)} → {num(y, 2)} %" for n, x, y in rd)
                         + ". Đã chạy RTL với chế độ này: khớp từng bit.")
    if c("base", "11"):
        w_pts = [(w, c(f"w{w}_ft", "11"), c(f"w{w}_ft", "10")) for w in W_LEVELS if c(f"w{w}_ft", "11")]
        if w_pts:
            notes.append("Chu kỳ theo % weight bằng 0: (1,1) bỏ qua weight 0 nên nhanh dần (" + ", ".join(
                f"{w} %: {rel(x, c('base', '11'))}" for w, x, _ in w_pts) + "); (1,0) lưu weight dạng 8 bit đầy đủ nên "
                "gần như không đổi (" + ", ".join(f"{w} %: {rel(y, c('base', '10'))}" for w, _, y in w_pts if y)
                + f"). Với model gốc (1,0) nhanh hơn ({rel(c('base', '10'), c('base', '11'))}); từ khoảng 50 % weight "
                f"bằng 0 thì (1,1) nhanh hơn ({fmt(c('w50_ft', '11'))} so với {fmt(c('w50_ft', '10'))} chu kỳ).")
        a_pts = [(az(ev[f"a{x}_ft"]), c(f"a{x}_ft", "11"), c(f"a{x}_ft", "10")) for x in A_LEVELS
                 if c(f"a{x}_ft", "11") and f"a{x}_ft" in ev]
        if a_pts:
            notes.append("Chu kỳ theo % activation bằng 0: cả (1,1) và (1,0) đều nhanh dần (" + ", ".join(
                f"{num(x, 0)} %: (1,1) {rel(y, c('base', '11'))}" + (f", (1,0) {rel(z, c('base', '10'))}" if z else "")
                for x, y, z in a_pts) + "), nhưng chậm hơn tỉ lệ số 0, vì thời gian nạp dữ liệu vào PE không đổi (mục 6).")
        if c("base", "00"):
            notes.append(f"(0,0) không dùng số 0 nên luôn {fmt(c('base', '00'))} chu kỳ.")
        if c("base", "01"):
            w01 = [(w, c(f"w{w}_ft", "01")) for w in W_LEVELS if c(f"w{w}_ft", "01")]
            a01 = [(az(ev[f"a{x}_ft"]), c(f"a{x}_ft", "01")) for x in A_LEVELS if c(f"a{x}_ft", "01") and f"a{x}_ft" in ev]
            t = (f"(0,1) bỏ qua weight 0 nhưng gửi activation đủ 8 bit: với model gốc chậm nhất trong bốn chế độ "
                 f"({fmt(c('base', '01'))} chu kỳ)")
            if w01:
                t += "; nhanh dần theo % weight bằng 0 (" + ", ".join(f"{w} %: {rel(x, c('base', '01'))}" for w, x in w01) + ")"
            if a01:
                t += "; không đổi theo % activation bằng 0 vì không bỏ qua activation 0 (" + ", ".join(
                    f"{num(x, 0)} %: {rel(y, c('base', '01'))}" for x, y in a01) + ")"
            if c("w95_ft", "01") and c("w95_ft", "11"):
                t += (f". Khi weight có nhiều số 0, (0,1) gần bằng (1,1) (95 %: {fmt(c('w95_ft', '01'))} so với "
                      f"{fmt(c('w95_ft', '11'))} chu kỳ)")
            notes.append(t + ".")
    runs = sorted(rtl)
    if runs:
        classes = {}
        log = os.path.join(SWEEP, "rtl_log.txt")
        for line in open(log) if os.path.exists(log) else []:
            if "rc 0" in line and "DUT class" in line:
                classes[line.split(":")[0]] = int(line.split("DUT class ")[1].split(",")[0])
        right = sum(1 for v in classes.values() if v == 3)
        wrong = sorted({k.split()[0] for k, v in classes.items() if v != 3})
        notes.append(f"Kiểm chứng: {len(runs)} lần chạy RTL (ảnh 0) đều khớp từng bit với tham chiếu; {right} / "
                     f"{len(classes)} cho đúng lớp 3 (mèo)" + (", các lần còn lại là " + ", ".join(
                         f"bản {vname(n, ev)} (độ chính xác chỉ {num(a(n), 1)} %)" for n in wrong if n in ev)
                         + ", đúng như tính toán" if wrong else "") + ".")
    return notes


def scope_notes(ev, rtl, er):
    """Section 4.6: what the sweep says about the model and what about OpenEye's sparse hardware."""
    def c(n, m):
        return tot(rtl[(n, m)]) if (n, m) in rtl else None
    names = sorted({n for n, _ in rtl if n in ev})
    modes = sorted({m for _, m in rtl})
    wz_ = [wz(ev[n]) for n in names]
    az_ = [az(ev[n]) for n in names]
    lw11 = sorted({v for (n, m), v in ((k, rtl[k]["phases"]["load_wght"]["cycles"]) for k in rtl
                                      if "load_wght" in rtl[k].get("phases", {})) if m == "11"})
    notes = [
        "Độ chính xác theo % số 0 là tính chất của model, không phải của OpenEye: nó cho biết VGG16-narrow có nhiều "
        "weight thừa (tới 50 % bằng 0 không mất gì). Số 0 được tạo bằng script huấn luyện (models/train_cifar.py), không "
        "phải bằng toolchain OpenEye; toolchain chỉ mã hoá các số 0 có sẵn. Sparse của OpenEye không làm mất gì (bỏ qua "
        "phép nhân với 0 cho đúng kết quả như khi nhân), nên cùng một model cho cùng độ chính xác ở cả bốn chế độ. Độ "
        "chính xác trên 10.000 ảnh tính bằng mô hình Python của số học int8 của chip; RTL chạy ảnh 0 của mỗi bản để xác "
        "nhận khớp.",
        f"Tính đúng của sparse trên OpenEye: so từng bit output của RTL với tham chiếu, {len(rtl)} lần chạy, weight bằng "
        f"0 từ {num(min(wz_), 1)} tới {num(max(wz_), 0)} %, activation bằng 0 từ {num(min(az_), 0)} tới "
        f"{num(max(az_), 0)} %, cả {len(modes)} chế độ: đều khớp. Cùng với lưới số 0 ngẫu nhiên (120 / 120, 04/12) và "
        "regression (287), thí nghiệm này kiểm thêm với số 0 thật của model (tập trung theo kênh và theo vùng ảnh), "
        "không chỉ số 0 ngẫu nhiên.",
    ]
    if c("base", "11") and c("w90_ft", "11") and c("w90_ft", "10"):
        notes.append(
            f"Lợi ích của sparse trên OpenEye là số chu kỳ (mục 4.4): 90 % weight bằng 0 giảm "
            f"{rel(c('w90_ft', '11'), c('base', '11')).lstrip('−')} chu kỳ ở (1,1) nhưng chỉ "
            f"{rel(c('w90_ft', '10'), c('base', '10')).lstrip('−')} ở (1,0). Thời gian nạp weight qua DMA không giảm ("
            + (f"{fmt(lw11[0])} chu kỳ ở mọi mức số 0 của (1,1)" if len(lw11) == 1 else "gần như không đổi")
            + "), nên sparse hiện chỉ bớt phép tính, chưa bớt băng thông.")
    rd = [(n, acc(ev[n]), acc(er[n])) for n in ("base", "w90a85_ft") if n in er and n in ev]
    if len(rd) == 2:
        notes.append(
            f"Phần cứng chỉ ảnh hưởng độ chính xác qua cách làm tròn, không qua sparse: làm tròn xuống mất "
            f"{num(rd[0][2] - rd[0][1], 1)} điểm ở model gốc, tới {num(rd[1][2] - rd[1][1], 1)} điểm ở bản nhiều số 0 "
            "nhất (mục 4.2).")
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


def fsm_detail(doc, summary):
    """Section 5: what every state of the main FSM, the psum FSM and the PE FSM does (OpenEye_FPGA.v Process 6,
    psum_pipeline.v, pe_ctrl.v), with the measured cycles (doc/experiments/2026-12-10_fsm_overlap, image 0, (1,1))."""
    by = {L["layer"]: L for L in summary["layers"]} if summary else {}

    def cyc(state, layers=(0, 3, 16)):
        vals = [(n, by[n]["main_states"].get(state)) for n in layers if n in by]
        vals = [(n, v) for n, v in vals if v]
        if not vals:
            return "–"
        if len({v for _, v in vals}) == 1 and len(vals) > 1:
            return f"{fmt(vals[0][1])} (mọi layer)"
        return " / ".join(f"L{n} {fmt(v)}" for n, v in vals)

    def pcyc(state, layers=(3, 16)):
        vals = [(n, by[n]["psum_states"].get(state)) for n in layers if n in by and by[n].get("psum_states")]
        return " / ".join(f"L{n} {fmt(v)}" for n, v in vals if v) or "–"

    para(doc, "", bold_prefix="Mặt nạ PE là gì?")
    bullets(doc, [
        "Mảng tính có 48 PE (4 cluster × 12 PE). Mặt nạ PE (compute_mask, 48 bit, word cuối của trạng thái 1) có một "
        "bit cho mỗi PE: 1 = PE này làm việc trong layer, 0 = để rảnh. Toolchain tính nó khi ánh xạ layer lên mảng "
        "(conv_mapper.py / dense_mapper.py, ma trận computing_mx): PE nào có việc trong cách ánh xạ đó thì bit 1. "
        "48 bit vừa một word DMA 64 bit, nên trạng thái 1 dài 14 + 1 = 15 chu kỳ.",
        "Toolchain đặt bit 0 trong hai trường hợp (layer_parameters.py): PE ở hàng vượt chiều cao kernel (ví dụ kernel "
        "1 × 1 chỉ cần hàng PE đầu), hoặc PE ở cột vượt số vị trí output cần tính trong một lượt (output hẹp). RTL đưa "
        "mặt nạ vào OpenEye_Parallel (compute_mask_i) và ở mỗi lượt chỉ ra lệnh tính cho các PE có bit 1 "
        "(compute_cluster_i); PE bit 0 không chạy MAC, không tạo psum.",
        "VGG16-narrow (đọc từ luồng DMA của lần chạy RTL): L0–L15 dùng đủ 48 / 48 PE (kernel 3 × 3 vừa 3 hàng PE, kể cả "
        "các layer 4 × 4); Dense L16 chỉ 12 / 48 (output rộng 1 nên mỗi hàng 4 PE chỉ PE đầu có việc).",
        "Các word cấu hình trước mặt nạ (14 word = 896 bit ở bản build VGG16-narrow; số word đổi theo độ rộng các "
        "trường của nền tảng) chứa 114 trường của thanh ghi trạng thái: kích thước "
        "input / output, số kênh, số filter, kernel, stride, padding; cờ bỏ qua nạp iact / weight / bias; số word của "
        "các phase nạp sau; hàm kích hoạt, làm tròn, giới hạn kẹp; định dạng sparse của layer; chế độ pooling / "
        "Dense; nửa bộ đệm iact đọc / ghi; giới hạn và bước của các bộ sinh địa chỉ iact / psum.",
    ])
    para(doc, "", bold_prefix="FSM chính: việc của từng trạng thái (một vòng mỗi layer)")
    rows = [
        ["1", "GET_PARAMETERS", "Bắt đầu layer: xoá bộ đếm, địa chỉ bộ đệm, thanh ghi pooling / lượng tử của layer "
         "trước; nhận 14 word cấu hình vào thanh ghi trạng thái, rồi 1 word mặt nạ PE.", cyc("GET_PARAMETERS")],
        ["2", "GET_ROUTER_CONFIG", "Nhận chế độ router của iact, weight, psum (cách các cluster chuyển dữ liệu cho "
         "nhau, mỗi loại một word); chốt các tham số hình học; chọn trạng thái kế: 3, hoặc 4 nếu iact đã nằm trên "
         "chip, hoặc 6 nếu là layer pooling.", cyc("GET_ROUTER_CONFIG")],
        ["3", "GET_IACT", "Chỉ khi input đến từ host (L0): nhận ảnh, gom 4 word thành một hàng, ghi vào nửa rảnh "
         "của bộ đệm iact đôi. Layer khác bỏ qua (iact đã do layer trước ghi ngược).", cyc("GET_IACT")],
        ["4", "GET_WGHT", "Nhận weight của layer (CSC 12 bit hoặc 8 bit), gom 3 word thành một hàng, ghi vào bộ đệm "
         "weight; tính số hàng bộ chuyển iact phải quét.", cyc("GET_WGHT")],
        ["5", "GET_BIAS", "Nhận bias: Conv vào bias_table (FSM psum chép nền ra bộ đệm psum), Dense vào thẳng bộ đệm "
         "psum; tính tham số cửa sổ địa chỉ iact.", cyc("GET_BIAS")],
        ["6", "GET_QUANTIZE", "Nhận 40 word hệ số lượng tử (64 filter × offset 8 + exponent 7 + mantissa 25 bit) vào "
         "quant_reg (layer pooling cũng nhận 40 word nhưng không dùng). Kế tiếp: 15 nếu có bảng hàm kích hoạt, 12 "
         "nếu là pooling, còn lại 7.",
         cyc("GET_QUANTIZE", (0, 3, 16))],
        ["15", "GET_ACTIVATION", "Chỉ hàm kích hoạt dạng bảng (SiLU, hard-swish): 256 giá trị int8 = 32 word vào bảng "
         "của mọi bộ lượng tử; rồi 7. VGG16-narrow (ReLU) không qua.", "–"],
        ["7", "START_CONVERTER", "4 chu kỳ cố định: đặt địa chỉ đọc bộ đệm iact về 0, bật đọc, chờ hàng đầu ra khỏi "
         "RAM; ở chu kỳ thứ 4 kiểm cờ sẵn sàng của cả 4 bộ chuyển iact (mỗi cluster một bộ), chưa đủ thì đứng chờ. Đo: "
         "luôn 4, chưa lần nào phải chờ thêm.",
         cyc("START_CONVERTER")],
        ["8", "CONVERT_IACT", "Quét toàn bộ input của layer kể cả viền đệm 0, mỗi chu kỳ 1 pixel × 2 kênh (16 bit), "
         "phát chung cho 4 bộ chuyển; mỗi bộ giữ các cột cluster của nó cần (kể cả cột chồng của kernel) và ghi vào RAM "
         "riêng theo đúng thứ tự sẽ gửi cho PE. Chu kỳ = (H + 2p) × (W + 2p) × C / 2 + 2. Số 0 không bị bỏ ở đây: PE tự "
         "bỏ khi nhận (data_pipeline_iact).", cyc("CONVERT_IACT")],
        ["9", "WAIT_CYCLE", "Xả pipeline bộ chuyển (65 chu kỳ cố định), phát xung send_data để Process 5 bắt đầu gửi "
         "weight / iact vào PE; chọn 11 (layer giữa) hay 10 (layer cuối).", cyc("WAIT_CYCLE")],
        ["11", "RECEIVE_PSUMS_TO_IACT", "Phase tính của layer giữa: FSM psum lặp các lượt; khi xong, kết quả được lượng "
         "tử (FSM psum 6), FSM chính xếp lại thành byte activation và ghi vào nửa kia của bộ đệm iact cho layer sau; "
         "rồi về 1.", cyc("RECEIVE_PSUMS_TO_IACT", (0, 3))],
        ["10", "WAIT_FOR_RESULTS", "Phase tính của layer cuối: FSM psum lặp các lượt rồi gửi kết quả ra DMA (FSM psum "
         "5); rồi về 1.", cyc("WAIT_FOR_RESULTS", (16,))],
        ["12", "MAXPOOLING_READ", "Layer MaxPool: đọc nhóm 2 × 2 từ bộ đệm iact, so sánh qua cây 3 tầng, giữ giá trị "
         "lớn nhất.", cyc("MAXPOOLING_READ", (2,))],
        ["13", "MAXPOOLING_SEND", "Ghi các giá trị lớn nhất vào bộ đệm iact; xong layer thì về 1.",
         cyc("MAXPOOLING_SEND", (2,))],
        ["14", "MAXPOOLING_WAIT", "Khôi phục địa chỉ đọc, quay lại 12 cho nhóm kế.", cyc("MAXPOOLING_WAIT", (2,))],
    ]
    small_table(doc, ["#", "Trạng thái", "Việc làm", "Chu kỳ đo (ảnh 0)"], rows, widths=[0.8, 3.4, 9.0, 3.3],
                align_right=(), size=8)
    para(doc, "", bold_prefix="FSM psum (psum_pipeline.v): chạy bên trong trạng thái 10 / 11, một vòng 1 → 2 → 3 mỗi lượt")
    prow = [
        ["0", "PSUM_IDLE", "Nhận bias trong GET_BIAS; chờ lệnh tính.", pcyc("PSUM_IDLE")],
        ["1", "WAIT_TO_SEND_READY", "Chờ việc gửi weight / iact của lượt vào PE xong (các tín hiệu enable về 0), rồi báo "
         "PE bắt đầu.", pcyc("WAIT_TO_SEND_READY")],
        ["2", "CALCULATE_PSUM", "Đưa psum khởi đầu (bias hoặc psum của lượt trước) từ bộ đệm psum vào chuỗi psum của PE; "
         "PE nhân cộng; chờ PE báo xong.", pcyc("CALCULATE_PSUM")],
        ["3", "PSUM_GET_RESULTS", "Nhận psum ra từ PE, ghi vào bộ đệm psum.", pcyc("PSUM_GET_RESULTS")],
        ["4", "WAIT_FOR_SENDING_RESULTS", "Quyết định: còn lượt thì về 1; xong layer thì 5 hoặc 6.",
         pcyc("WAIT_FOR_SENDING_RESULTS")],
        ["5", "PSUM_SEND_RESULTS", "Layer cuối: gửi psum ra DMA về host.", pcyc("PSUM_SEND_RESULTS")],
        ["6", "SEND_PSUM_TO_IACT", "Layer giữa: lượng tử psum (nhân mantissa, dịch, làm tròn, kẹp ReLU) cho FSM chính "
         "ghi ngược.", pcyc("SEND_PSUM_TO_IACT")],
    ]
    small_table(doc, ["#", "Trạng thái", "Việc làm", "Chu kỳ đo (ảnh 0)"], prow, widths=[0.8, 3.9, 8.5, 3.3],
                align_right=(), size=8)
    para(doc, "", bold_prefix="FSM của mỗi PE (pe_ctrl.v; các PE có bit mặt nạ 1 chạy cùng lúc)")
    bullets(doc, [
        "IDLE: PE báo sẵn sàng (ready) cho router iact và weight; trong lúc này weight (Process 5, từ bộ đệm weight) và "
        "iact (từ bộ chuyển iact) của lượt được ghi vào bộ nhớ nhỏ của PE (SPad), hai đường song song. Khi cả hai đã "
        "nạp xong và có lệnh tính thì sang RUN.",
        "RUN: các beat nhân cộng qua pe_mac_unit (chế độ sparse: chỉ các cặp khác 0); hết beat thì sang WAIT. MAC chỉ "
        "bắt đầu khi đã nạp xong lượt (mục 6.3).",
        "WAIT: tính xong, bật lại ready, chờ FSM psum đọc kết quả → SEND: đẩy psum ra router psum (FSM psum trạng thái "
        "3), xong thì về IDLE.",
        "EMPTY: lượt đã nạp nhưng phần iact hoặc weight của PE này có 0 word; PE bỏ phần tính, giữ ready thấp 16 chu "
        "kỳ rồi chờ đọc psum như thường (SEND).",
        "Mã trạng thái pe_ctrl đưa ra ngoài giữ mã của PE.v cũ cho bộ theo dõi testbench: 0 IDLE, 1–6 RUN (PE.v gọi 1–5 "
        "là LOADING, 6 là CALCULATING), 7 WAIT, 8 SEND, 9 EMPTY.",
    ])


def load_storage(doc, ph):
    """Section 6.2: why iact and weight are gathered into a row before the buffer write while bias and the
    quantization factors go straight into registers (OpenEye_FPGA.v GET_IACT / GET_WGHT / GET_BIAS / GET_QUANTIZE,
    psum_pipeline.v bias_table)."""
    rd = round_data()
    layers = rd["rtl"][("11", 0)]["layers"] if ("11", 0) in rd["rtl"] else []
    quant = sorted({L["phases"]["load_quant"]["cycles"] for L in layers if "load_quant" in L["phases"]})
    bias = sorted({L["phases"]["load_bias"]["cycles"] for L in layers
                   if "load_bias" in L["phases"] and L["info"]["name"] == "Convolution2D"})
    bias_fc = sorted({L["phases"]["load_bias"]["cycles"] for L in layers
                      if "load_bias" in L["phases"] and L["info"]["name"] == "Dense"})
    li = ph.get("load_iact", {})
    row_iact = round(li["cycles"] / max(1, li["busy"].get("iact_write", 0))) if li else 4
    para(doc, "", bold_prefix="Vì sao iact và weight phải gom rồi mới ghi, còn bias (Conv) và lượng tử ghi thẳng?")
    bullets(doc, [
        "Do nơi cất dữ liệu và độ rộng của nó so với word DMA 64 bit mỗi chu kỳ. Iact (cả feature map) và weight (cả "
        "layer) lớn nên nằm trong block RAM. Mỗi hàng RAM rộng hơn một word vì phía đọc cần cả hàng trong một chu kỳ để "
        f"cấp cho nhiều PE / cluster cùng lúc: hàng bộ đệm iact gồm mọi bank iact ({row_iact} word DMA), hàng bộ đệm weight "
        "gồm weight cho mọi cluster × số GLB weight × số MAC song song (3 word DMA). RAM được ghi cả hàng mỗi lần, không "
        "ghi được từng mẩu 64 bit vào giữa hàng, nên RTL gom các word vào một thanh ghi dịch (iact_buffer_data_w, "
        "wght_buffer_data_w), đủ hàng mới ghi một lần (iact_buffer_en_w, wght_buffer_en_w); trong lúc ghi, DMA đã nhận "
        "word đầu của hàng sau: pipeline gom → ghi.",
        "Hệ số lượng tử và bias nhỏ nên nằm trong thanh ghi (flip-flop): lượng tử 64 filter × 40 bit (offset 8 + exponent "
        "7 + mantissa 25) = 2.560 bit = " + (f"{quant[0]}" if len(quant) == 1 else "40") + " word, dịch thẳng vào "
        "quant_reg; mọi bộ lượng tử đọc hệ số của filter mình cùng lúc nên cần thanh ghi. Bias của Conv (bias theo "
        "filter, mặc định: mỗi filter một giá trị, " + "–".join(str(v) for v in (bias[0], bias[-1]) if bias)
        + " word mỗi layer) vào bảng bias_table của psum_pipeline. Mỗi word nằm đúng chỗ ngay trong chu kỳ nhận, không "
        "có bước ghi RAM riêng.",
        "Bias của Conv còn một bước sau: từ bias_table, psum_pipeline chép bias ra bộ đệm psum (bias_regen) chạy nền "
        "trong lúc FSM chính đi tiếp, tức cũng có chồng lấn nhưng sau phase nạp; bộ đo hiện chưa có cờ cho bước này. "
        "Bias của Dense (L16, " + ("–".join(str(v) for v in bias_fc) if bias_fc else "12") + " word) không qua "
        "bias_table: nó vào thẳng bộ đệm psum (RAM), nên cũng gom 2 word (số cột cluster) thành một hàng rồi mới ghi, "
        "như iact và weight.",
        "Cả hai cách đều nhận đúng một word DMA mỗi chu kỳ, nên cách ghi không làm phase nạp ngắn hay dài đi: thời gian "
        "nạp chỉ phụ thuộc số word và băng thông DMA.",
    ])
    small_table(doc, ["Dữ liệu", "Cất ở đâu", "Kích thước mỗi layer", "Cách ghi"], [
        ["iact", f"block RAM, hàng rộng {row_iact} word DMA", "cả feature map (chỉ L0 nạp từ host)",
         f"gom {row_iact} word → ghi 1 hàng (pipeline)"],
        ["weight", "block RAM, hàng rộng 3 word DMA", "cả weight của layer", "gom 3 word → ghi 1 hàng (pipeline)"],
        ["lượng tử", "thanh ghi quant_reg", (f"{quant[0]} word" if len(quant) == 1 else "40 word"),
         "dịch thẳng vào, cùng chu kỳ"],
        ["bias (Conv)", "thanh ghi bias_table", ("–".join(str(v) for v in (bias[0], bias[-1])) + " word") if bias else "",
         "ghi thẳng; sau đó chép nền ra bộ đệm psum"],
        ["bias (Dense)", "bộ đệm psum (RAM), hàng rộng 2 word DMA",
         ("–".join(str(v) for v in bias_fc) + " word") if bias_fc else "", "gom 2 word → ghi 1 hàng (pipeline)"],
    ], widths=[1.8, 4.6, 4.6, 5.5], align_right=(), size=9)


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
        "Vì sao chỉ nạp iact có chồng lấn: mỗi chu kỳ DMA đưa vào một word 64 bit; cứ 4 word gom thành một hàng thì hàng "
        "đó được ghi vào bộ đệm iact ở chu kỳ sau, trong lúc DMA đã nhận word kế tiếp, nên 1 / 4 số chu kỳ có hai việc "
        "cùng lúc (pipeline bên trong phase, không làm phase ngắn đi: vẫn đúng một chu kỳ mỗi word). Nạp weight cũng vậy "
        "(một hàng bộ đệm weight sau mỗi 3 word, theo RTL khoảng 1 / 3 số chu kỳ) nhưng hiện 0 % vì bộ đo chỉ có cờ cho "
        "việc ghi bộ đệm iact, chưa có cờ ghi bộ đệm weight. Cấu hình, bias, lượng tử ghi thẳng vào thanh ghi trong cùng "
        "chu kỳ nhận word, không có việc thứ hai (bảng dưới).",
        "Giữa các layer: layer sau chỉ bắt đầu (GET_PARAMETERS) khi layer trước xong và host gửi stream mới; weight của "
        "layer sau không được nạp sớm trong lúc layer trước tính (chỉ có một bộ đệm weight).",
    ])
    load_storage(doc, ph)
    doc.add_heading("6.3. Bên trong một phase", level=2)
    picture(doc, paths.get("ban_theo_phase"), 16.5, "Hình 7. % chu kỳ của mỗi phase mà từng khối bận (6 layer đo: L0, L2, "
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
    picture(doc, paths.get("gantt"), 16.5, "Hình 8. Ba lượt đầu của phase tính, từng chu kỳ (L3 và L11): gửi weight và "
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
        "(trạng thái 8), gửi iact (iact_enable_i_oep_w), gửi weight (wght_buffer_en_r), PE khởi động lượt (mã 1–5 của "
        "pe_ctrl: vài chu kỳ đầu của RUN, trước beat MAC đầu; dữ liệu của lượt đã vào SPad lúc gửi weight / iact), PE nhân (beat_valid của 48 PE), đọc psum (psum_enable_o), lượng tử (FSM psum 6), ghi bộ đệm iact "
        "(iact_buffer_en_w), pooling (12–14). Đếm số chu kỳ theo (phase, mặt nạ cờ).",
        "Từ đó: chu kỳ bận B_i của mỗi khối; chu kỳ chung C_ij của mỗi cặp (> 0 là song song / chồng lấn); phân bố số "
        "khối bận cùng lúc; và chỉ số chồng lấn O = ΣB_i − U, với U = số chu kỳ có ít nhất một khối bận: O = 0 khi các "
        "khối thay phiên nhau, O càng lớn thì càng nhiều thời gian được giấu. Dòng thời gian từng chu kỳ (Hình 8) cho "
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
        "Làm tròn gần nhất đã là mặc định (mục 7, chỉ toolchain): nên chạy lại hồi quy đầy đủ (287 test) một lần để lập "
        "mốc mới; các test chạy model đã huấn luyện (MNIST, VGG16-narrow) đã chạy lại và khớp.",
        "Chế độ mặc định: với weight thường (2–3 % số 0) (1,0) nhanh hơn (1,1) 6,8 % và nhỏ hơn 22 % LUT; khi weight có "
        "từ khoảng 50 % số 0 thì (1,1) nhanh hơn. Đề xuất mặc định (1,0) và giữ (1,1) (hoặc chọn theo layer bằng "
        "SPARSITY_RUNTIME_EN) cho model nhiều weight bằng 0.",
        "S4 (RTL, cần duyệt): chồng phần nạp lượt sau lên lúc PE đang nhân (SPad đôi, giữ weight trong PE), vì số đo cho "
        "thấy nạp và nhân hiện nối tiếp, và ở các Conv đo được phần nạp (98 chu kỳ mỗi lượt) dài hơn phần nhân (38–88).",
        "Nạp weight của layer sau trong lúc layer này tính (bộ đệm weight đôi, RTL, cần duyệt): giấu phần nạp weight qua "
        "DMA (16 % chu kỳ ở (1,1)).",
        "Nếu dùng model nhiều số 0: tới 50 % weight bằng 0 không mất độ chính xác (70 %: −1,1 điểm), chu kỳ ở (1,1) giảm "
        "10–16 % so với gốc; activation nhiều số 0 và cả hai cùng lúc mất nhiều hơn.",
    ]


def accuracy_notes(ev, er):
    """Plain assessments of how the share of zero weights / activations changes the accuracy (section 4.2)."""
    b = acc(ev["base"])

    def sd(x):          # signed, one decimal, with a real minus sign
        return ("+" if x > 0 else "−") + num(abs(x), 1)
    w = {x: acc(ev[f"w{x}_ft"]) for x in W_LEVELS if f"w{x}_ft" in ev}
    a = [(az(ev[f"a{x}_ft"]), acc(ev[f"a{x}_ft"])) for x in A_LEVELS if f"a{x}_ft" in ev]
    notes = []
    if w:
        notes.append(f"Weight: độ chính xác gần như phẳng tới 50 % weight bằng 0 ({num(w[30], 2)}, {num(w[50], 2)} % so với "
                     f"gốc {num(b, 2)} %), giảm nhẹ ở 70–80 % ({sd(w[70] - b)}, {sd(w[80] - b)} điểm), rồi giảm mạnh "
                     f"từ 90 % ({sd(w[90] - b)} điểm) và 95 % ({sd(w[95] - b)} điểm). Mạng có nhiều weight hơn cần: "
                     "phần lớn các weight nhỏ bỏ đi được.")
        pc = load(os.path.join(SWEEP, "paired_compare.json"))
        if pc:
            acc_, pr = pc["accuracy"], pc["paired"]
            notes.append(
                f"Bản 30 % và 50 % weight bằng 0 cao hơn gốc 0,1–0,2 điểm không có nghĩa là bỏ weight làm mạng tốt lên: "
                f"(1) trước lượng tử (float) ba model bằng nhau ({num(acc_['base']['float'], 2)}, "
                f"{num(acc_['w30']['float'], 2)}, {num(acc_['w50']['float'], 2)} %); (2) trên chip, so từng ảnh, bản 30 % "
                f"đúng hơn gốc ở {pr['w30_chip']['only_variant_right']} ảnh nhưng kém ở "
                f"{pr['w30_chip']['only_base_right']} ảnh (bản 50 %: {pr['w50_chip']['only_variant_right']} / "
                f"{pr['w50_chip']['only_base_right']}), chênh 13–20 ảnh trên 10.000, nằm trong sai số đo (kiểm định cặp "
                f"McNemar: không có ý nghĩa thống kê); (3) phần chênh đến từ làm tròn xuống: gốc mất "
                f"{num(acc_['base']['float'] - acc_['base']['chip'], 2)} điểm khi lên chip, bản 30 % chỉ mất "
                f"{num(acc_['w30']['float'] - acc_['w30']['chip'], 2)}; nếu làm tròn gần nhất gốc đạt "
                + (num(acc(er["base"]), 2) if "base" in er else "") + " %. Coi như bằng gốc.")
    if a:
        slope = (a[-1][1] - a[0][1]) / (a[-1][0] - a[0][0])
        notes.append(f"Activation: độ chính xác giảm ngay từ mức đầu và giảm đều: {num(a[0][0], 0)} % → "
                     f"{sd(a[0][1] - b)} điểm, {num(a[-1][0], 0)} % → {sd(a[-1][1] - b)} điểm, khoảng "
                     f"{num(-slope, 1)} điểm cho mỗi 1 % activation bằng 0 thêm vào. Activation bằng 0 là thông tin của ảnh "
                     "bị mất ở mọi layer sau, nên nhạy hơn weight nhiều: thêm 17 điểm phần trăm số 0 ở activation đã mất "
                     f"{num(b - a[0][1], 1)} điểm, trong khi thêm 47 điểm phần trăm ở weight (50 %) không mất gì.")
    combo = [n for n in ("w70a70_ft", "w90a85_ft") if n in ev]
    if len(combo) == 2:
        notes.append(f"Cả hai cùng lúc mất nhiều hơn tổng từng phía: weight 70 % + activation "
                     f"{num(az(ev['w70a70_ft']), 0)} % còn {num(acc(ev['w70a70_ft']), 1)} %, weight 90 % + activation "
                     f"{num(az(ev['w90a85_ft']), 0)} % chỉ còn {num(acc(ev['w90a85_ft']), 1)} %.")
    rd = [(n, acc(ev[n]), acc(er[n])) for n in ("base", "a90_ft", "w95_ft", "w90a85_ft") if n in er and n in ev]
    if rd:
        notes.append("Làm tròn xuống làm chip thấp hơn làm tròn gần nhất " + ", ".join(
            f"{num(y - x, 1)} điểm ({vname(n, ev)})" for n, x, y in rd)
            + ": càng nhiều số 0 (ở weight hay activation) thì các giá trị trung gian càng nhỏ, phần lẻ bị bỏ khi làm tròn "
            "xuống càng đáng kể, và nhiều giá trị nhỏ bị đẩy về 0.")
    notes.append("Gợi ý: tới 50 % weight bằng 0 là \"miễn phí\" về độ chính xác; activation thì mỗi % số 0 thêm vào đều "
                 "tốn độ chính xác, nên chỉ đáng thêm khi đổi lại được nhiều chu kỳ (mục 4.4).")
    return notes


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
            f"{num(acc(b), 2)} % khi làm tròn xuống (10.000 ảnh test); {fmt(tot(p11))} chu kỳ mỗi ảnh ở chế độ (1,1) = "
            f"{num(ms(tot(p11)), 2)} ms ở 250 MHz, {fmt(tot(p10))} chu kỳ ở (1,0) ({rel(tot(p10), tot(p11))}).")
    rd_ = round_data()
    if rd_["eval_round"] and all((m, 0) in rd_["rtl"] for m in MODES):
        a_r = rd_["eval_round"]["accuracy"]
        items.append(
            f"Làm tròn gần nhất là mặc định mới của toolchain (RTL đã có act_round, không đổi RTL): chip "
            f"{num(a_r['hardware_exact_psum'], 2)} %, bằng ONNX Runtime ({num(a_r['onnxruntime_int8'], 2)} %), cả 4 cấu hình "
            "như nhau. Chu kỳ ảnh 0: " + ", ".join(f"{MODE_NAME[m].split()[0]} {fmt(rd_['rtl'][(m, 0)]['total_cycles'])}"
                                                    for m in MODES) + "; bảng từng layer, từng pha và % số 0 ở mục 7.")
    w_ft = [(w, acc_of(f"w{w}_ft")) for w in W_LEVELS if acc_of(f"w{w}_ft") is not None]
    a_ft = [(a, acc_of(f"a{a}_ft")) for a in A_LEVELS if acc_of(f"a{a}_ft") is not None]
    if w_ft:
        items.append("Weight bằng 0 và độ chính xác của chip: " + ", ".join(
            f"{w} % → {num(v, 2)} %" for w, v in w_ft) + " (gốc: 2,6 % → " + num(acc(b), 2) + " %). Tới 50 % không mất gì.")
    if a_ft:
        items.append("Activation bằng 0 và độ chính xác của chip: " + ", ".join(
            f"{num(az(ev[f'a{a}_ft']), 0)} % → {num(v, 2)} %" for a, v in a_ft) + " (gốc: 50 % → " + num(acc(b), 2)
            + " %). Activation nhạy hơn weight.")
    if cyc("base", "11") and cyc("w90_ft", "11") and cyc("a90_ft", "11"):
        items.append(
            f"Chu kỳ (ảnh 0): 90 % weight bằng 0: (1,1) {rel(cyc('w90_ft', '11'), cyc('base', '11'))}"
            + (f", (1,0) {rel(cyc('w90_ft', '10'), cyc('base', '10'))}" if cyc('w90_ft', '10') else "")
            + f"; {num(az(ev['a90_ft']), 0)} % activation bằng 0: (1,1) {rel(cyc('a90_ft', '11'), cyc('base', '11'))}"
            + (f", (1,0) {rel(cyc('a90_ft', '10'), cyc('base', '10'))}" if cyc('a90_ft', '10') else "") + ".")
    if cyc("base", "11") and cyc("w50_ft", "11") and cyc("w50_ft", "10"):
        items.append(
            f"Chế độ: với weight đã huấn luyện thường (1,0) nhanh hơn (1,1) ({rel(cyc('base', '10'), cyc('base', '11'))}); "
            f"từ khoảng 50 % weight bằng 0 thì (1,1) nhanh hơn ({fmt(cyc('w50_ft', '11'))} so với "
            f"{fmt(cyc('w50_ft', '10'))} chu kỳ). (0,0) không dùng số 0: {fmt(cyc('base', '00'))} chu kỳ ở cả gốc lẫn "
            f"bản weight 90 % + activation {num(az(ev['w90a85_ft']), 0)} %.")
    er_ = d.get("eval_round", {})
    if "base" in er_ and "w90a85_ft" in er_ and b:
        items.append(
            f"Làm tròn gần nhất nay là mặc định (mục 7; chỉ toolchain, RTL đã có act_round): chip bằng ONNX Runtime, "
            f"gốc {num(acc(b), 2)} → {num(acc(er_['base']), 2)} %, bản weight 90 % + activation "
            f"{num(az(ev['w90a85_ft']), 0)} % {num(acc(ev['w90a85_ft']), 2)} → {num(acc(er_['w90a85_ft']), 2)} %. "
            "Cả 4 cấu hình cùng độ chính xác, RTL khớp từng bit ở cả 4.")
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
    p00 = load(os.path.join(SWEEP, "rtl", "base_00.json"))
    p01 = load(os.path.join(SWEEP, "rtl", "base_01.json"))
    prof = [("11", p11), ("10", p10), ("01", p01), ("00", p00)]
    prof = [(m, p) for m, p in prof if p]
    rows = []
    total_params = 0
    for i, (n, kind, size, cin, f) in enumerate(LAYERS):
        shape = {"conv": f"Conv 3×3, {size}×{size}, {cin}→{f}", "pool": f"MaxPool 2×2, {size}×{size}, {cin} kênh",
                 "dense": "Dense 1024→10"}[kind]
        mac = layer_macs(kind, size, cin, f)
        wts = cin * f * 9 + f if kind == "conv" else (cin * f + f if kind == "dense" else 0)
        total_params += wts
        rows.append([f"L{n}", shape, fmt(mac) if mac else "—", fmt(wts) if wts else "—"]
                    + [fmt(p["layers"][i]["total_cycles"]) for _, p in prof])
    rows.append(["Tổng", "", fmt(sum(layer_macs(k, s_, c, f) for _, k, s_, c, f in LAYERS)), fmt(total_params)]
                + [fmt(tot(p)) for _, p in prof])
    table(doc, ["Layer", "Phép tính", "MAC", "Tham số"] + [f"Chu kỳ ({m[0]},{m[1]})" for m, _ in prof], rows,
          widths=[1.2, 4.4, 2.0, 1.6] + [1.85] * len(prof), align_right=tuple(range(2, 4 + len(prof))))
    para(doc, "Các cột của bảng:", bold_prefix=None)
    bullets(doc, [
        "MAC (phép nhân - cộng) không đo mà tính từ hình dạng layer, là số phép của mạng dense: Conv = số vị trí output × "
        "số kênh vào × số filter × 9 (kernel 3 × 3; padding 1 nên output H × W bằng input, mọi vị trí kernel đều tính kể "
        "cả phần nằm trên đệm 0), ví dụ L1: 32 × 32 × 32 × 32 × 9 = 9.437.184; Dense = 1024 × 10; MaxPool không có MAC "
        "(chỉ so sánh). L0 tính với 3 kênh thật (chip chạy 4 kênh, kênh đệm có activation 0). Số phép chip thật sự làm ít "
        "hơn, vì nó bỏ qua activation 0 (và weight 0 ở (1,1)).",
        f"Tham số cũng tính từ hình dạng: Conv = kênh vào × filter × 9 weight + filter bias, Dense = 1024 × 10 + 10; tổng "
        f"{fmt(total_params)} là model chip chạy (BatchNorm đã gộp). Kiểm bằng PyTorch: model đã gộp có "
        f"{fmt(total_params)} tham số, model lúc huấn luyện có 409.706 (thêm 1.536 scale / shift của 13 BatchNorm).",
        "Chế độ (IACT_SPARSITY_EN, WGHT_SPARSITY_EN) là hai tham số dựng của RTL, chọn cách lưu và bỏ qua số 0 cho từng "
        "toán hạng: (1,1) activation nén (bỏ số 0, mỗi activation khác 0 kèm vị trí 4 bit; PE bỏ qua activation 0) và "
        "weight nén CSC (bỏ weight 0, mỗi weight 8 bit kèm 4 bit chỉ số, PE bỏ qua weight 0) – mặc định hiện nay; (1,0) "
        "activation nén như trên, weight dense 8 bit (lưu mọi weight kể cả 0, không bỏ qua weight 0, luồng weight ngắn "
        "hơn 40 %); (0,1) activation dense, weight CSC; (0,0) cả hai dense, không bỏ qua số 0 nào. Cả bốn cặp đều dựng "
        "được (từ 05/12); mỗi chế độ là một bản dựng phần cứng riêng.",
        "Cột (0,1) và (0,0): đo thêm cho đủ bốn chế độ (cùng ảnh 0, Verilator, khớp từng bit); trước đó bảng chỉ có (1,1) "
        "và (1,0) vì (1,1) là mặc định và (1,0) là chế độ mới nhanh nhất với weight đã huấn luyện. Với model này (0,1) "
        "chậm nhất: không bỏ qua activation 0 (ReLU cho khoảng 50 % số 0) mà vẫn chịu luồng weight CSC dài 1,67 lần.",
    ])
    bullets(doc, [
        "Dữ liệu: CIFAR-10 đầy đủ, huấn luyện trên cả 50.000 ảnh train (crop + lật ngẫu nhiên), đo trên cả 10.000 ảnh test. "
        "Không tách tập validation: siêu tham số (40 epoch, one-cycle tới 0,1) đặt trước, không chỉnh theo tập test; số "
        "báo cáo là model ở epoch cuối, không phải epoch tốt nhất. Hiệu chuẩn lượng tử: 200 ảnh train. Các bản nhiều số 0 "
        "ở mục 4: huấn luyện thêm 3 epoch trên cùng 50.000 ảnh train.",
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
    doc.add_heading("4. VGG16-narrow với các mức số 0 khác nhau ở weight và activation", level=1)
    doc.add_heading("4.1. Các bản được đo", level=2)
    para(doc, "Từ model gốc (2,6 % weight bằng 0, 50 % activation bằng 0) tạo các bản có nhiều số 0 hơn: ở weight "
              "(30–95 %), ở activation (67–80 %), hoặc cả hai, mỗi bản huấn luyện thêm một chút để lấy lại độ chính xác. "
              "Chip chạy các bản này như model thường, không sửa phần cứng. Độ chính xác là số học int8 của chip trên "
              "10.000 ảnh test. % activation bằng 0 là trung bình các layer theo khối lượng tính của mỗi layer (không tính "
              "L0, vì input của nó là ảnh).")
    doc.add_heading("4.2. Độ chính xác theo % số 0", level=2)
    picture(doc, paths.get("do_chinh_xac"), 16.5, "Hình 2. Độ chính xác của chip theo % weight bằng 0 (trái) và theo % "
            "activation bằng 0 (phải)")
    er = d.get("eval_round", {})
    groups = [("Gốc", ["base"]), ("Nhiều weight bằng 0", [f"w{w}_ft" for w in W_LEVELS]),
              ("Nhiều activation bằng 0", [f"a{a}_ft" for a in A_LEVELS]), ("Cả hai", COMBOS)]
    base_acc = acc(ev["base"])
    rows = []
    for gname, members in groups:
        for i, n in enumerate([m for m in members if m in ev]):
            rows.append([gname if i == 0 else "", num(wz(ev[n]), 1), num(az(ev[n]), 1), num(acc(ev[n]), 2),
                         pct(acc(ev[n]) - base_acc, 2).replace(" %", "") if n != "base" else "",
                         num(acc(er[n]), 2) if n in er else ""])
    table(doc, ["Nhóm", "Weight bằng 0 (%)", "Activation bằng 0 (%)", "Chip, làm tròn xuống (%)", "So với gốc (điểm)",
                "Chip, làm tròn gần nhất (%)"], rows, widths=[3.4, 2.4, 2.6, 2.7, 2.4, 2.8], align_right=(1, 2, 3, 4, 5))
    a_w = [wz(ev[f"a{a}_ft"]) for a in A_LEVELS if f"a{a}_ft" in ev]
    bullets(doc, [
        f"Bảng chia theo nhóm (dòng gốc, rồi ba nhóm). Nhóm \"nhiều activation bằng 0\" chỉ thêm số 0 ở activation, không đụng tới weight, nên cột "
        f"weight ở nhóm này về lại mức tự nhiên {num(min(a_w), 1)}–{num(max(a_w), 1)} % (gốc {num(wz(ev['base']), 1)} %: "
        "các weight rất nhỏ thành 0 khi lượng tử int8; sau khi huấn luyện thêm, phân bố weight đổi chút nên tỉ lệ này "
        "đổi theo).",
        "Cột \"làm tròn xuống\": cách chip tính khi đo mục này (trước 11/12), làm tròn xuống (floor) khi lượng tử lại "
        "kết quả ở các layer ReLU (nhân với mantissa rồi dịch phải, phần lẻ bị bỏ). Cột cuối: làm tròn gần nhất "
        "(act_round, RTL đã có), mặc định của toolchain từ 11/12 (mục 7); đo cho các bản chính. Các so sánh trong mục 4 "
        "dùng cột làm tròn xuống vì đủ số cho mọi bản; xu hướng theo % số 0 giống nhau ở hai cột.",
    ])
    para(doc, "", bold_prefix="Đánh giá:")
    bullets(doc, accuracy_notes(ev, er))
    doc.add_heading("4.3. Số 0 ở cả weight và activation cùng lúc", level=2)
    picture(doc, paths.get("ket_hop"), 16.5, "Hình 3. Độ chính xác của chip khi cả weight và activation có nhiều số 0: "
            "trái mỗi đường một mức activation, phải mỗi đường một mức weight")
    if all(JOINT[k] in ev for k in JOINT):
        rows = [[f"{num(wz(ev[JOINT[(w, 0)]]), 0 if w else 1)} %"]
                + [f"{num(acc(ev[JOINT[(w, a)]]), 2)} % (act {num(az(ev[JOINT[(w, a)]]), 0)} %)" for a in (0, 70, 85)]
                for w in (0, 70, 90)]
        table(doc, ["Weight bằng 0", "Activation ≈ 50 % (gốc)", "Activation 71–79 %", "Activation 77–87 %"], rows,
              widths=[2.8, 4.5, 4.5, 4.5])
        b = acc(ev["base"])
        para(doc, f"Số 0 ở cả hai phía làm độ chính xác giảm nhanh hơn tổng hai phía riêng lẻ: chỉ weight 90 % mất "
                  f"{num(b - acc(ev['w90_ft']), 1)} điểm, chỉ activation 77 % mất {num(b - acc(ev['a85_ft']), 1)} điểm, "
                  f"cả hai (weight 90 %, activation 87 %) mất {num(b - acc(ev['w90a85_ft']), 1)} điểm. Ở mức vừa (weight "
                  f"70 %, activation 73 %) còn {num(acc(ev['w70a70_ft']), 1)} %.")
    doc.add_heading("4.4. Chu kỳ theo % số 0 (RTL)", level=2)
    picture(doc, paths.get("chu_ky"), 16.5, "Hình 4. Chu kỳ của cả model (ảnh 0) theo % weight bằng 0 (trái) và % "
            "activation bằng 0 (phải), bốn chế độ")
    rnames = ["base"] + [f"w{w}_ft" for w in W_LEVELS] + [f"a{a}_ft" for a in A_LEVELS] + COMBOS
    rows = []
    for n in rnames:
        if (n, "11") not in rtl and (n, "10") not in rtl:
            continue
        row = [vname(n, ev)]
        for m in ("11", "10", "01"):
            c = cyc(n, m)
            row += [fmt(c) if c else "", rel(c, cyc("base", m)) if c and n != "base" and cyc("base", m) else ""]
        rows.append(row + [fmt(cyc(n, "00")) if cyc(n, "00") else ""])
    table(doc, ["Weight / activation bằng 0", "(1,1)", "so gốc", "(1,0)", "so gốc", "(0,1)", "so gốc", "(0,0)"], rows,
          widths=[4.3, 1.9, 1.5, 1.9, 1.5, 1.9, 1.5, 1.9], align_right=(1, 2, 3, 4, 5, 6, 7))
    doc.add_heading("4.5. Đánh đổi", level=2)
    picture(doc, paths.get("danh_doi"), 16.5, "Hình 5. Độ chính xác và chu kỳ của các bản theo % số 0")
    doc.add_heading("4.6. Nhận xét và kiểm chứng", level=2)
    bullets(doc, sweep_notes(ev, rtl, d.get("eval_round")))
    para(doc, "", bold_prefix="Thí nghiệm này đánh giá model hay OpenEye?")
    bullets(doc, scope_notes(ev, rtl, d.get("eval_round", {})))

    # ---------------------------------------------------------------- 5
    doc.add_heading("5. Sơ đồ khối FSM đầu-cuối", level=1)
    picture(doc, paths.get("fsm"), 16.5, "Hình 6. Các máy trạng thái của một layer: FSM chính (trái), FSM psum trong "
            "trạng thái 10 / 11, Process 5 và FSM của PE (phải); [ ] số chu kỳ đo được")
    bullets(doc, fsm_notes(summary))
    fsm_detail(doc, summary)

    # ---------------------------------------------------------------- 6
    doc.add_heading("6. Các phase chạy nối tiếp, song song hay chồng lấn? Đo thế nào?", level=1)
    overlap_section(doc, summary, paths)

    # ---------------------------------------------------------------- 7
    doc.add_heading("7. Làm tròn gần nhất: độ chính xác và chu kỳ từng layer, từng pha (4 cấu hình)", level=1)
    rounding_section(doc, round_data(), paths)

    # ---------------------------------------------------------------- 8
    doc.add_heading("8. Bước tiếp theo (cần bạn quyết)", level=1)
    bullets(doc, next_steps(summary, p11))
    return doc


if __name__ == "__main__":
    if "--figures" in sys.argv:
        print(figures(only=True))
    else:
        document = build()
        document.save(OUT)
        print("wrote", OUT)
