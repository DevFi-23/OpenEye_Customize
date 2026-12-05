#!/usr/bin/env python3
# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Build the eighth Word progress report (weekly, Vietnamese, dated 2026-12-04, week 27/11 - 04/12). Topic asked by the
user: the cases with different sparsity of weights and activations in the current measurements, the weaknesses of the
old design, the direction taken this week (split SPARSITY_EN, block PE pe_b, PE.v removed, the new mode with sparse
activations and dense 8-bit weights), a detailed explanation of the new mode, and the comparison of latency, cycles and
bandwidth of the new mode against the old ones in every case.

Inputs (all measured, nothing typed in except the clock and the list of this week's commits):
  doc/perf/baseline_2026-11-18/ (12 cases, (1,1), before this week) and doc/perf/baseline_2026-12-02_mixed/ ((1,0))
  doc/perf/activation_2026-11-18/trained_<act>_img0_<sparse|dense>.json and activation_2026-12-02_mixed/ (trained MNIST)
  doc/perf/paper_table3_2026-11-18{,_dense,_relu_sparse}/, paper_table3_2026-12-02_{mixed,relu_mixed,relu_dense}/
  doc/perf/zero_grid_2026-11-20/ (PE.v sparse, dense) and zero_grid_2026-12-04/ (pe_b sparse and (1,0))
  doc/synth/2026-11-22_route4ns_fix51_zu7ev, 2026-12-01_route4ns_peb_zu7ev, 2026-12-02_route4ns_{mixed,dense_peb}_zu7ev

    ~/tools/docenv/bin/python tools/report/make_progress_report_2026-12-04.py
Output: doc/reports/2026-12-04_TienDo/BaoCao_TienDo_OpenEye_2026-12-04.docx and the figure PNGs next to it.
"""

import json
import os
import re
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch, Patch  # noqa: E402
from docx import Document  # noqa: E402
from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402
from docx.shared import Cm, Pt  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_progress_report as base_report  # noqa: E402
from make_progress_report import bullets, fmt, para, table  # noqa: E402

REPO = base_report.REPO
PERF = os.path.join(REPO, "doc", "perf")
SYNTH = os.path.join(REPO, "doc", "synth")
OUT_DIR = os.path.join(REPO, "doc", "reports", "2026-12-04_TienDo")
OUT = os.path.join(OUT_DIR, "BaoCao_TienDo_OpenEye_2026-12-04.docx")
DATE = "04/12/2026"
CLOCK_NS = 4.0     # 250 MHz: met by every build of the comparison after place and route (section 6.6)

MODES = [("sparse", "(1,1) sparse"), ("dense", "(0,0) dense"), ("mixed", "(1,0) mới")]
MODE_VI = dict(MODES)
COLOR = {"sparse": "#2a78d6", "dense": "#eb6834", "mixed": "#1baf7a"}
SURFACE, INK, INK_2, GRID_C, AXIS = "#fcfcfb", "#0b0b0b", "#52514e", "#e8e7e2", "#d6d5cf"
GRAY, LIGHT, YELLOW = "#9b9a95", "#cfcec8", "#eda100"

BASE_OLD = os.path.join(PERF, "baseline_2026-11-18")
BASE_NEW = os.path.join(PERF, "baseline_2026-12-02_mixed")
ACT_OLD = os.path.join(PERF, "activation_2026-11-18")
ACT_NEW = os.path.join(PERF, "activation_2026-12-02_mixed")
T3 = {"sparse": os.path.join(PERF, "paper_table3_2026-11-18"), "dense": os.path.join(PERF, "paper_table3_2026-11-18_dense"),
      "mixed": os.path.join(PERF, "paper_table3_2026-12-02_mixed")}
T3R = {"sparse": os.path.join(PERF, "paper_table3_2026-11-18_relu_sparse"),
       "dense": os.path.join(PERF, "paper_table3_2026-12-02_relu_dense"),
       "mixed": os.path.join(PERF, "paper_table3_2026-12-02_relu_mixed")}
GRID_OLD = os.path.join(PERF, "zero_grid_2026-11-20")
GRID_NEW = os.path.join(PERF, "zero_grid_2026-12-04")
VIV = [("fix51", "(1,1), PE.v (mốc 22/11)", "2026-11-22_route4ns_fix51_zu7ev"),
       ("sparse", "(1,1), pe_b", "2026-12-01_route4ns_peb_zu7ev"),
       ("mixed", "(1,0), pe_b (mới)", "2026-12-02_route4ns_mixed_zu7ev"),
       ("dense", "(0,0), pe_b", "2026-12-02_route4ns_dense_peb_zu7ev")]

CASES12 = [("8x1_f4_q32_dma64", "Conv 8×1×4→4"), ("8x1_f4_q1024_dma64", "Conv 8×1×4→4, QUANT 1024"),
           ("16x3_f4_q32_dma64", "Conv 16×3×4→4"), ("32x3_f4_q32_dma64", "Conv 32×3×4→4"),
           ("32x3_f4_q32_dma32", "Conv 32×3×4→4, DMA 32 bit"), ("32x3_f16_q32_dma64", "Conv 32×3×4→16"),
           ("mnist1_28x28_c4_f32_q32_dma64", "Conv 28×28×4→32"), ("mnist2_14x14_c32_f32_q32_dma64", "Conv 14×14×32→32"),
           ("mnist3_8x8_c32_f32_q32_dma64", "Conv 8×8×32→32"), ("model_mnist16_c2", "Mạng MNIST nhỏ (4 layer)"),
           ("model_mnist_real_c1", "Mạng MNIST thật, 1 channel"), ("model_mnist_real_c2", "Mạng MNIST thật, 2 channel")]
ACTS = [("relu", "ReLU"), ("leaky_relu", "Leaky ReLU"), ("silu", "SiLU"), ("hardswish", "hard-swish")]
CONFIGS = [f"paper_cr{cr}_x{x}_y{y}" for y in (3, 4) for x in (2, 4) for cr in (1, 2, 4, 8)]
SHAPES = [("conv1", "Conv 28×28×1→16"), ("conv2", "Conv 14×14×16→32"), ("conv3", "Conv 7×7×32→32"),
          ("fc", "Dense 1568→32")]
AZ = ["0", "0.2", "0.4", "0.6", "0.8"]
COMMITS = [
    ("56d6de1", "30/11", "Bộ mô phỏng Verilator (OPENEYE_SIM), đo đường weight, thiết kế lại P1, rà upstream 0c5c303"),
    ("193060b", "30/11", "Thiết kế giao diện PE theo khối (P-B), các phép đo trả lời O1–O5 (không sửa RTL)"),
    ("133862e", "30/11", "Bước S1: tách SPARSITY_EN thành IACT_SPARSITY_EN / WGHT_SPARSITY_EN ở ngoài PE"),
    ("6d643cd", "01/12", "Bước S2.0: đo chu kỳ trống trong các lượt của PE cũ (không sửa RTL)"),
    ("3d3e78b", "01/12", "Bước S2.1: pe_mac_unit, khối MAC / psum"),
    ("4e646d1", "01/12", "Bước S2.2: pe_iact_unit, khối activation"),
    ("9feab1a", "01/12", "Bước S2.3: pe_wght_unit, khối weight"),
    ("d7c4e67", "01/12", "Bước S2.4: pe_ctrl và pe_b, so cạnh nhau với PE.v"),
    ("6e61211", "01/12", "Bước S2.5: cả hệ thống chạy với pe_b"),
    ("cba1714", "01/12", "Bước S2.6: Vivado với pe_b"),
    ("a4aa913", "03/12", "Bước D (pe_b là PE duy nhất, xoá PE.v) và S3 (chế độ (1,0))"),
]


# ---------------------------------------------------------------- helpers
def load(path):
    return json.load(open(path)) if os.path.exists(path) else None


def ph(x, name, key="cycles"):
    return (x or {}).get("phases", {}).get(name, {}).get(key, 0)


def num(x, digits=1):
    return f"{x:,.{digits}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def pct(x, digits=1):
    if round(x, digits) == 0:
        return "0 %"
    return ("+" if x > 0 else "−") + num(abs(x), digits) + " %"


def rel(new, old, digits=1):
    return pct(100.0 * (new - old) / old, digits)


def sgn(n):
    return "0" if n == 0 else ("+" if n > 0 else "−") + fmt(abs(int(n)))


def us(cycles):
    return cycles * CLOCK_NS / 1000.0


def dma_words(p):
    return sum(v.get("in_accepted", 0) + v.get("out_words", 0) for v in p["phases"].values())


def dma_bytes(p):
    return dma_words(p) * int(p["config"].get("DMA_BITWIDTH", 64)) // 8


def mbps(p):
    """Average DMA throughput of the run in MB/s: bytes moved / latency at 250 MHz."""
    return dma_bytes(p) / us(p["total_cycles"])


def zero_share(layer, what):
    d = layer["info"].get(what) or {}
    return 100.0 * d.get("zeros", 0) / d["values"] if d.get("values") else None


def lname(layer):
    i = layer["info"]
    if i["name"].startswith("Conv"):
        return f"Conv {i['iact_size_x']}×{i['iact_size_y']}×{i['channels']}→{i['filters']}"
    if i["name"].startswith("Dense"):
        return f"Dense {i['iact_size_x']}→{i['filters']}"
    return f"Pool {i['iact_size_x']}×{i['iact_size_y']}"


def caption(doc, text):
    cap = doc.add_paragraph(text)
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.runs[0].italic = True
    cap.runs[0].font.size = Pt(10)


def new_figure(w, h, rows=1, cols=1, **kw):
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9})
    fig, axes = plt.subplots(rows, cols, figsize=(w, h), dpi=200, **kw)
    fig.patch.set_facecolor(SURFACE)
    return fig, axes


def style_axes(ax, grid_axis="y"):
    ax.set_facecolor(SURFACE)
    ax.tick_params(colors=INK_2, length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(AXIS)
    getattr(ax, grid_axis + "axis").grid(True, color=GRID_C, linewidth=0.6)
    ax.set_axisbelow(True)


def kfmt(v, _=None):
    return fmt(int(v))


def synth_numbers(dirname):
    """LUT / FF post-route, BRAM tile, URAM, DSP, WNS post-route, per-PE LUT / FF (post-synthesis) of a synth folder."""
    d = os.path.join(SYNTH, dirname)

    def util(name, fname):
        for line in open(os.path.join(d, fname), errors="replace"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if cells and cells[0] == name and len(cells) > 1:
                return float(cells[1]) if "." in cells[1] else int(cells[1])
        return None

    lines = open(os.path.join(d, "timing_summary_route.txt"), errors="replace").read().splitlines()
    wns = next(float(lines[i + 2].split()[0]) for i, l in enumerate(lines) if l.strip().startswith("WNS(ns)"))
    pes = []
    for line in open(os.path.join(d, "utilization_hier.txt"), errors="replace"):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 11 and re.search(r"\.pe$", cells[0]):
            pes.append((int(cells[2]), int(cells[6])))
    return {"lut": util("CLB LUTs", "utilization_route.txt"), "ff": util("CLB Registers", "utilization_route.txt"),
            "bram": util("Block RAM Tile", "utilization_route.txt"), "uram": util("URAM", "utilization_route.txt"),
            "dsp": util("DSPs", "utilization_route.txt"), "wns": wns,
            "pe_lut": sum(p[0] for p in pes) / len(pes), "pe_ff": sum(p[1] for p in pes) / len(pes)}


def pe_path_slack(dirname):
    """Worst post-route slack of the paths through a PE (pe_paths_route.txt of s26_detail.tcl), or None."""
    path = os.path.join(SYNTH, dirname, "pe_paths_route.txt")
    if not os.path.exists(path):
        return None
    m = re.search(r"Slack \(MET\) :\s+([-\d.]+)ns", open(path, errors="replace").read())
    return float(m.group(1)) if m else None


def project_module(name):
    """Load src/open_eye/<name>.py on its own (the report environment does not install the open_eye package)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, os.path.join(REPO, "src", "open_eye", name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sv(v):
    """Signed value with a typographic minus."""
    return ("−" + str(-v)) if v < 0 else str(v)


def iact_store(values, c0):
    """What data_pipeline_iact stores for one pass in sparse mode (doc/experiments/2026-11-30_pe_b_checks, S2.2 tests):
    every non-zero value with its index in the pass as 4-bit tag, and after every group of C0 values the number of
    values stored so far in the address SPad."""
    data, addr = [], []
    for i, v in enumerate(values):
        if v:
            data.append((i, v))
        if (i + 1) % c0 == 0:
            addr.append(len(data))
    return data, addr


def wght_store(columns, m0):
    """Words of the CSC stream (project encoder, conv_wght_encoding.encode_columns) and the two SPads the weight writer
    fills (wght_pipeline_model.load, the cycle model that matched data_pipeline_wght.v write for write); checked by
    decoding the columns back."""
    enc = project_module("conv_wght_encoding")
    mdl = project_module("wght_pipeline_model")
    block = (len(columns) * m0 + 1) // 2
    words = enc.encode_columns(columns, 2, block, block)
    packed = [sum((((v & 0xFF) | (oh << 8)) << (12 * k)) for k, (v, oh) in enumerate(w)) for w in words]
    addr, data, _ = mdl.load(packed, m0)
    decoded, ptrs = mdl.read_columns(addr, data, len(columns), m0)
    assert decoded == columns, (decoded, columns)
    return words, [addr[k] for k in range(len(columns))], enc.FILLER


def rtl_lines(names):
    return sum(sum(1 for _ in open(os.path.join(REPO, "hdl", n))) for n in names)


# ---------------------------------------------------------------- data
def data():
    d = {"b12": {}, "mn": {}, "t3": {}, "t3r": {}, "grid": {}, "viv": {}}
    for case, _ in CASES12:
        d["b12"][(case, "sparse")] = load(os.path.join(BASE_OLD, case + ".json"))
        d["b12"][(case, "mixed")] = load(os.path.join(BASE_NEW, case + ".json"))
    for a, _ in ACTS:
        for m in ("sparse", "dense"):
            d["mn"][(a, m)] = load(os.path.join(ACT_OLD, f"trained_{a}_img0_{m}.json"))
        d["mn"][(a, "mixed")] = load(os.path.join(ACT_NEW, f"trained_{a}_img0_mixed.json"))
    for c in CONFIGS:
        for m in ("sparse", "dense", "mixed"):
            d["t3"][(c, m)] = load(os.path.join(T3[m], c + ".json"))
            d["t3r"][(c, m)] = load(os.path.join(T3R[m], c + ".json"))
    for s, _ in SHAPES:
        for a in AZ:
            for w in ("0", "0.4", "0.8"):
                d["grid"][(s, w, a, "pev")] = load(os.path.join(GRID_OLD, f"grid_{s}_w{w}_a{a}_sparse.json"))
                d["grid"][(s, w, a, "sparse")] = load(os.path.join(GRID_NEW, f"g4_{s}_w{w}_a{a}_sparse.json"))
                d["grid"][(s, w, a, "mixed")] = load(os.path.join(GRID_NEW, f"g4_{s}_w{w}_a{a}_mixed.json"))
            d["grid"][(s, "0", a, "dense")] = load(os.path.join(GRID_OLD, f"grid_{s}_w0_a{a}_dense.json"))
    for key, _, dirname in VIV:
        d["viv"][key] = synth_numbers(dirname)
    return d


def tot(p):
    return p["total_cycles"]


# ---------------------------------------------------------------- figures
def box(ax, x, y, w, h, text, fc, ec=INK_2, size=8, bold=False, color=INK):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08", fc=fc, ec=ec, lw=1.0))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=size, color=color,
            fontweight="bold" if bold else "normal", linespacing=1.25)


def arrow(ax, x0, y0, x1, y1, text=None, dy=0.12, size=7.5):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0), arrowprops=dict(arrowstyle="-|>", color=INK_2, lw=1.1))
    if text:
        ax.text((x0 + x1) / 2, (y0 + y1) / 2 + dy, text, ha="center", va="bottom" if dy >= 0 else "top",
                fontsize=size, color=INK_2, linespacing=1.2)


def figure_pe(path):
    fig, ax = new_figure(9.6, 5.0)
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 6.4)
    ax.axis("off")
    # control
    box(ax, 3.2, 5.25, 5.6, 0.9, "pe_ctrl: FSM của lượt (IDLE / RUN / WAIT / SEND / EMPTY)\nready ra router, pass_start, run, "
        "psum_select; lượt kết thúc sau beat cuối", "#eef3fb", size=7.5)
    # iact unit
    box(ax, 0.15, 1.2, 3.5, 3.6, "", "#eef8f3")
    ax.text(1.9, 4.55, "pe_iact_unit", ha="center", fontsize=8.5, fontweight="bold", color=INK)
    box(ax, 0.35, 3.45, 3.1, 0.8, "Bộ ghi (data_pipeline_iact):\nbỏ activation = 0, gắn nhãn vị trí 4 bit", "white",
        size=7)
    box(ax, 0.35, 2.35, 3.1, 0.8, "SPad địa chỉ iact (số activation)\nSPad dữ liệu iact 16 × 12 bit", "white", size=7)
    box(ax, 0.35, 1.35, 3.1, 0.7, "Bộ đọc + FIFO 2 ô:\n1 token mỗi chu kỳ", "white", size=7)
    # weight unit
    box(ax, 4.25, 1.2, 3.55, 3.6, "", "#fdf3e7")
    ax.text(6.02, 4.55, "pe_wght_unit (weight dense)", ha="center", fontsize=8.5, fontweight="bold", color=INK)
    box(ax, 4.45, 3.45, 3.15, 0.8, "Bộ ghi (data_pipeline_wght):\nword 2 × 8 bit, giữ cả weight = 0", "white", size=7)
    box(ax, 4.45, 2.35, 3.15, 0.8, "SPad dữ liệu weight (RAMB18)\n192 word × 16 bit, cột = ⌈M0/2⌉ word", "white",
        size=7)
    box(ax, 4.45, 1.35, 3.15, 0.7, "Tầng E: e_ptr ← vị trí × ⌈M0/2⌉\n(thanh ghi), rồi đọc ⌈M0/2⌉ word", "white", size=7)
    # mac unit
    box(ax, 8.45, 1.2, 3.4, 3.6, "", "#f3effa")
    ax.text(10.15, 4.55, "pe_mac_unit", ha="center", fontsize=8.5, fontweight="bold", color=INK)
    box(ax, 8.65, 3.45, 3.0, 0.8, "2 bộ nhân 8 × 8 bit\n+ 2 bộ cộng 20 bit", "white", size=7)
    box(ax, 8.65, 2.35, 3.0, 0.8, "SPad psum (theo filter),\nchuyển tiếp khoảng cách 1 và 2", "white", size=7)
    box(ax, 8.65, 1.35, 3.0, 0.7, "Đọc ra: psum + psum vào\n(cộng dồn qua cột PE)", "white", size=7)
    # inputs / outputs
    arrow(ax, 1.9, 0.35, 1.9, 1.2)
    ax.text(1.9, 0.1, "router iact: 24 bit = 2 × (8 bit + nhãn 4 bit)", ha="center", fontsize=7, color=INK_2)
    arrow(ax, 6.02, 0.35, 6.02, 1.2)
    ax.text(6.02, 0.1, "router weight: 16 bit = 2 × 8 bit (cũ: 2 × 12 bit)", ha="center", fontsize=7, color=INK_2)
    arrow(ax, 10.15, 1.2, 10.15, 0.35)
    ax.text(10.15, 0.1, "psum ra: 20 bit", ha="center", fontsize=7, color=INK_2)
    arrow(ax, 3.65, 1.7, 4.25, 1.7)
    arrow(ax, 7.8, 1.7, 8.45, 1.7)
    ax.text(3.95, 1.05, "token {giá trị, vị trí, last}", ha="center", va="top", fontsize=6.8, color=INK_2)
    ax.text(8.12, 1.05, "beat {iact, 2 weight, 2 địa chỉ psum}", ha="center", va="top", fontsize=6.8, color=INK_2)
    for x in (1.9, 6.02, 10.15):
        ax.plot([x, x], [5.25, 4.8], color=LIGHT, lw=1.0, ls="--")
    fig.tight_layout()
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)


def figure_array(path):
    fig, ax = new_figure(9.6, 4.4)
    ax.set_xlim(0, 12)
    ax.set_ylim(-0.55, 5.6)
    ax.axis("off")
    # chip: 2 x 2 clusters
    box(ax, 0.1, 0.9, 3.4, 3.9, "", "#f4f4f1")
    ax.text(1.8, 4.5, "Chip (OpenEye_FPGA)", ha="center", fontsize=8.5, fontweight="bold", color=INK)
    ax.text(1.8, 4.15, "DMA, bộ đệm, 2 × 2 cluster", ha="center", fontsize=7, color=INK_2)
    for cx in range(2):
        for cy in range(2):
            hl = (cx, cy) == (1, 1)
            box(ax, 0.35 + cx * 1.55, 1.15 + cy * 1.45, 1.35, 1.2, "cluster\nGLB + router\n+ 12 PE", "#e6eefb" if hl
                else "white", ec=COLOR["sparse"] if hl else INK_2, size=6.8)
    ax.annotate("", xy=(4.25, 3.2), xytext=(3.27, 3.2), arrowprops=dict(arrowstyle="-|>", color=GRAY, lw=1.0, ls="--"))
    # one cluster: 4 x 3 PE grid
    x0, y0, w, h, gx, gy = 4.9, 1.1, 1.35, 0.85, 0.35, 0.3
    box(ax, 4.3, 0.55, 7.55, 4.6, "", "#fbfbfa")
    ax.text(8.1, 4.88, "PE_cluster: lưới 4 cột × 3 hàng (gen_X × gen_Y), giống nhau trước và sau", ha="center",
            fontsize=8, fontweight="bold", color=INK)
    for i in range(4):
        for j in range(3):
            x, y = x0 + i * (w + gx), y0 + (2 - j) * (h + gy)
            hl = (i, j) == (0, 0)
            box(ax, x, y, w, h, "pe_b\n(trước: PE.v)" if hl else "PE", "#eef8f3" if hl else "white",
                ec=COLOR["mixed"] if hl else INK_2, size=6.8 if hl else 7.5)
            if j > 0:
                ax.annotate("", xy=(x + w * 0.75, y + h + gy), xytext=(x + w * 0.75, y + h),
                            arrowprops=dict(arrowstyle="-|>", color=COLOR["dense"], lw=1.0))
    for j in range(3):
        y = y0 + (2 - j) * (h + gy) + h / 2
        ax.annotate("", xy=(x0, y), xytext=(4.45, y), arrowprops=dict(arrowstyle="-|>", color=YELLOW, lw=1.4))
    for i in range(4):
        x = x0 + i * (w + gx) + w * 0.75
        ax.annotate("", xy=(x, 4.6), xytext=(x, y0 + 2 * (h + gy) + h), arrowprops=dict(arrowstyle="-|>",
                    color=COLOR["dense"], lw=1.0))
        ax.annotate("", xy=(x0 + i * (w + gx) + w * 0.3, y0), xytext=(x0 + i * (w + gx) + w * 0.3, 0.6),
                    arrowprops=dict(arrowstyle="-|>", color=COLOR["sparse"], lw=1.0))
    ax.text(4.35, 0.2, "→ vàng: weight vào từ trái, 1 làn mỗi hàng PE (16 bit ở (1,0), 24 bit ở (1,1))", fontsize=7,
            color="#9a6b00")
    ax.text(4.35, -0.12, "↑ xanh: activation qua router iact, mỗi PE chọn nguồn (iact_select)", fontsize=7,
            color=COLOR["sparse"])
    ax.text(4.35, -0.44, "↑ cam: psum cộng dồn theo cột, PE trên cùng ra router psum", fontsize=7, color=COLOR["dense"])
    fig.tight_layout()
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)


def figure_pe_old_new(path, old_lines, new_lines):
    fig, axes = new_figure(9.8, 5.0, 1, 2)
    for ax in axes:
        ax.set_xlim(0, 6)
        ax.set_ylim(0, 6.2)
        ax.axis("off")
    # ---- old: PE.v
    ax = axes[0]
    box(ax, 0.05, 0.15, 5.9, 5.95, "", "#f6f6f4")
    ax.text(3.0, 5.78, f"Trước: PE.v (1 module, {fmt(old_lines)} dòng)", ha="center", fontsize=8.5, fontweight="bold",
            color=INK)
    box(ax, 0.25, 4.35, 5.5, 1.15, "FSM sparse (gen_sparse_fsm, ≈740 dòng)\nhoặc FSM dense (gen_dense_fsm, ≈460 dòng)\n"
        "chọn lúc dựng bằng SPARSITY_EN; 10 trạng thái", "#fde9e7", ec="#c0392b", size=7)
    cols = [("activation", ["data_pipeline_iact", "SPad địa chỉ iact", "SPad dữ liệu iact"]),
            ("weight", ["data_pipeline_wght", "SPad địa chỉ weight", "SPad dữ liệu\nweight (RAMB18)"]),
            ("MAC / psum", ["2 nhân + 2 cộng", "adder tree", "SPad psum × 2"])]
    for k, (name, items) in enumerate(cols):
        x = 0.25 + k * 1.87
        ax.text(x + 0.82, 3.75, name, ha="center", va="center", fontsize=7.5, color=INK_2)
        for r, it in enumerate(items):
            box(ax, x, 2.75 - r * 0.97, 1.65, 0.8, it, "white", size=6.6)
        ax.plot([x + 0.82, x + 0.82], [4.35, 3.92], color="#c0392b", lw=1.0, ls="--")
    ax.text(3.0, 0.42, "FSM đặt trực tiếp mọi địa chỉ SPad, bật MAC, ready,\npsum_select ở từng chu kỳ (đường đứt)",
            ha="center", fontsize=7, color="#c0392b")
    # ---- new: pe_b
    ax = axes[1]
    box(ax, 0.05, 0.15, 5.9, 5.95, "", "#f6f6f4")
    ax.text(3.0, 5.78, f"Nay: pe_b (5 file, {fmt(new_lines)} dòng)", ha="center", fontsize=8.5, fontweight="bold",
            color=INK)
    box(ax, 0.25, 4.6, 5.5, 0.9, "pe_ctrl: 1 FSM của lượt (IDLE / RUN / WAIT / SEND / EMPTY)\nchỉ lo đầu lượt, cuối lượt, "
        "ready, psum_select", "#eef3fb", ec=COLOR["sparse"], size=7)
    blocks = [("pe_iact_unit", ["bộ ghi + 2 SPad iact", "bộ đọc + FIFO 2 ô"], "#eef8f3"),
              ("pe_wght_unit", ["bộ ghi + SPad weight", "tầng F (CSC) / E"], "#fdf3e7"),
              ("pe_mac_unit", ["2 nhân + 2 cộng", "SPad psum +\nchuyển tiếp"], "#f3effa")]
    for k, (name, items, fc) in enumerate(blocks):
        x = 0.25 + k * 1.95
        box(ax, x, 1.2, 1.6, 3.0, "", fc)
        ax.text(x + 0.8, 3.92, name, ha="center", fontsize=7.5, fontweight="bold", color=INK)
        for r, it in enumerate(items):
            box(ax, x + 0.1, 2.55 - r * 1.15, 1.4, 0.9, it, "white", size=6.4)
        ax.plot([x + 0.8, x + 0.8], [4.6, 4.2], color=COLOR["sparse"], lw=1.0, ls="--")
    for k, lab in enumerate(("token", "beat")):
        x = 0.25 + k * 1.95 + 1.6
        ax.annotate("", xy=(x + 0.35, 2.7), xytext=(x, 2.7), arrowprops=dict(arrowstyle="-|>", color=INK_2, lw=1.1))
        ax.text(x + 0.175, 2.45, lab, ha="center", va="top", fontsize=6.5, color=INK_2, rotation=90)
    ax.text(3.0, 0.45, "trong lượt các khối tự chạy, nối bằng luồng token / beat\n(valid / ready); pe_ctrl chỉ có vài "
            "tín hiệu tới các khối", ha="center", fontsize=7, color=COLOR["sparse"])
    fig.tight_layout()
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)


def pass_schedule(mode, iacts, wpc):
    """Cycle of the first beat, the beats, WAIT and psum_select of one pass, relative to s (LOADING_1), from the
    timing rules that test/cocotb_pe_b/pe_b_tb.py checks for every pass (first beat s + 5 / s + 2 / s + 4; WAIT L + 1, or
    L - 1 with dense activations and dense weights; psum_select L + 2)."""
    toks = [i for i, v in enumerate(iacts) if v != 0 or mode == "dense"]
    first = {"sparse": 5, "dense": 2, "mixed": 4}[mode]
    beats = [(first + k, t, j) for k, (t, j) in enumerate((t, j) for t in toks for j in range(wpc))]
    last = beats[-1][0]
    wait = last - 1 if mode == "dense" else last + 1
    return beats, wait, last + 2


def figure_pass(path, iacts, wpc):
    fig, ax = new_figure(9.6, 3.3)
    rows = [("sparse", 2), ("dense", 1), ("mixed", 0)]
    end = 0
    for mode, y in rows:
        beats, wait, sel = pass_schedule(mode, iacts, wpc)
        ax.barh(y, 1, left=0, height=0.5, color=LIGHT, edgecolor=SURFACE)
        ax.text(0.5, y, "s", ha="center", va="center", fontsize=7, color=INK)
        for c, t, j in beats:
            ax.barh(y, 1, left=c, height=0.5, color=COLOR[mode], edgecolor=SURFACE, linewidth=1.2)
            ax.text(c + 0.5, y, f"{t}", ha="center", va="center", fontsize=6.5, color="white")
        ax.plot([wait + 0.5], [y + 0.36], marker="v", color=INK, markersize=5)
        ax.plot([sel + 0.5], [y + 0.36], marker="*", color=YELLOW, markersize=8)
        ax.text(sel + 1.2, y, f"psum sẵn sàng ở s + {sel}", va="center", fontsize=7.5, color=INK_2)
        end = max(end, sel + 8)
    ax.set_yticks([y for _, y in rows])
    ax.set_yticklabels([MODE_VI[m] for m, _ in rows], color=INK)
    ax.set_xlim(0, end)
    ax.set_xlabel("chu kỳ từ đầu lượt (s = LOADING_1); số trong ô = vị trí activation của beat", color=INK_2)
    style_axes(ax, "x")
    ax.legend(handles=[Patch(color=LIGHT, label="đầu lượt"),
                       plt.Line2D([], [], marker="v", color=INK, ls="", label="WAIT (ready lên)"),
                       plt.Line2D([], [], marker="*", color=YELLOW, ls="", markersize=8, label="psum_select")],
              loc="lower right", frameon=False, fontsize=7.5)
    fig.tight_layout()
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)


def figure_grid(d, path):
    fig, axes = new_figure(9.6, 6.2, 2, 2)
    xs = [float(a) * 100 for a in AZ]
    for ax, (s, title) in zip(axes.flat, SHAPES):
        style_axes(ax, "y")
        series = [("dense", "0", "(0,0) dense", COLOR["dense"], "-"),
                  ("sparse", "0", "(1,1) sparse, weight 0 %", COLOR["sparse"], "-"),
                  ("sparse", "0.8", "(1,1) sparse, weight 80 %", COLOR["sparse"], "--"),
                  ("mixed", "0", "(1,0) mới, weight 0 %", COLOR["mixed"], "-"),
                  ("mixed", "0.8", "(1,0) mới, weight 80 %", COLOR["mixed"], ":")]
        allv = []
        for mode, w, label, color, ls in series:
            ys = [tot(d["grid"][(s, w, a, mode)]) if d["grid"].get((s, w, a, mode)) else None for a in AZ]
            if all(v is not None for v in ys):
                allv += ys
                ax.plot(xs, ys, color=color, ls=ls, lw=2, marker="o", markersize=4, label=label)
        ax.set_title(title, fontsize=9, color=INK)
        ax.set_xticks(xs)
        ax.set_xticklabels([f"{int(x)} %" for x in xs])
        ax.yaxis.set_major_formatter(plt.FuncFormatter(kfmt))
        span = max(allv) - min(allv)
        ax.set_ylim(min(allv) - 0.15 * span, max(allv) + 0.1 * span)
    axes[1][0].set_xlabel("activation bằng 0 ở input của layer", color=INK_2)
    axes[1][1].set_xlabel("activation bằng 0 ở input của layer", color=INK_2)
    axes[0][0].set_ylabel("tổng chu kỳ của layer", color=INK_2)
    axes[1][0].set_ylabel("tổng chu kỳ của layer", color=INK_2)
    handles, labels = axes[0][0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=3, frameon=False, fontsize=8, handlelength=4)
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)


def figure_grid_old(d, path):
    """Zero grid of 2026-11-20 with the old PE (PE.v): (1,1) sparse at 0 / 40 / 80 % weight zeros and (0,0) dense.
    Shaded where (1,1) with weights of real models (0 % zeros) is slower than (0,0)."""
    fig, axes = new_figure(9.6, 6.2, 2, 2)
    xs = [float(a) * 100 for a in AZ]
    g = d["grid"]
    for ax, (s, title) in zip(axes.flat, SHAPES):
        style_axes(ax, "y")
        dn = [tot(g[(s, "0", a, "dense")]) for a in AZ]
        sp0 = [tot(g[(s, "0", a, "pev")]) for a in AZ]
        ax.fill_between(xs, sp0, dn, where=[x > y for x, y in zip(sp0, dn)], interpolate=True, color="#c0392b",
                        alpha=0.12, lw=0, label="(1,1) với weight như model thật chậm hơn (0,0)")
        ax.plot(xs, dn, color=COLOR["dense"], lw=2, marker="o", markersize=4, label="(0,0) dense")
        allv = list(dn)
        for w, ls, label in (("0", "-", "(1,1) sparse, weight 0 % (như model thật)"),
                             ("0.4", "--", "(1,1) sparse, weight 40 %"), ("0.8", ":", "(1,1) sparse, weight 80 %")):
            ys = [tot(g[(s, w, a, "pev")]) for a in AZ]
            allv += ys
            ax.plot(xs, ys, color=COLOR["sparse"], ls=ls, lw=2, marker="o", markersize=4, label=label)
        ax.set_title(title, fontsize=9, color=INK)
        ax.set_xticks(xs)
        ax.set_xticklabels([f"{int(x)} %" for x in xs])
        ax.yaxis.set_major_formatter(plt.FuncFormatter(kfmt))
        span = max(allv) - min(allv)
        ax.set_ylim(min(allv) - 0.15 * span, max(allv) + 0.1 * span)
    for ax in axes[1]:
        ax.set_xlabel("activation bằng 0 ở input của layer", color=INK_2)
    for ax in axes[:, 0]:
        ax.set_ylabel("tổng chu kỳ của layer", color=INK_2)
    handles, labels = axes[0][0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=2, frameon=False, fontsize=8, handlelength=4)
    fig.tight_layout(rect=(0, 0.1, 1, 1))
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)


def figure_mnist(d, path):
    fig, ax = new_figure(9.6, 3.8)
    style_axes(ax, "y")
    parts = [("load_wght", "nạp weight", YELLOW), ("compute", "tính toán", None), ("rest", "các pha khác", LIGHT)]
    x = 0
    ticks, labels = [], []
    for a, aname in ACTS:
        for m, _ in MODES:
            p = d["mn"][(a, m)]
            lw, cp = ph(p, "load_wght"), ph(p, "compute")
            vals = [lw, cp, tot(p) - lw - cp]
            bottom = 0
            for (key, _, c), v in zip(parts, vals):
                ax.bar(x, v, bottom=bottom, width=0.8, color=c or COLOR[m], edgecolor=SURFACE, linewidth=1.0)
                bottom += v
            ax.text(x, bottom + 2500, f"{tot(p) / 1000:.0f}k", ha="center", fontsize=7, color=INK)
            x += 1
        ticks.append(x - 2)
        labels.append(aname)
        x += 0.7
    ax.set_xticks(ticks)
    ax.set_xticklabels(labels, color=INK)
    ax.yaxis.set_major_formatter(plt.FuncFormatter(kfmt))
    ax.set_ylabel("chu kỳ (ảnh 0)", color=INK_2)
    handles = [Patch(color=COLOR[m], label=f"tính toán, {n}") for m, n in MODES] + \
              [Patch(color=YELLOW, label="nạp weight"), Patch(color=LIGHT, label="các pha khác")]
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=5, frameon=False, fontsize=7.5)
    fig.tight_layout()
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)


def figure_t3(d, path):
    fig, axes = new_figure(9.6, 5.4, 2, 1, sharex=True)
    labels = [c.replace("paper_", "").replace("_", " ").upper() for c in CONFIGS]
    xs = list(range(len(CONFIGS)))
    for ax, key, title in ((axes[0], "t3", "Mạng Bảng 2, dữ liệu của paper (ít activation bằng 0)"),
                           (axes[1], "t3r", "Mạng Bảng 2 có ReLU")):
        style_axes(ax, "y")
        for k, (m, off) in enumerate((("dense", -0.2), ("mixed", 0.2))):
            ys = [100.0 * (tot(d[key][(c, m)]) - tot(d[key][(c, "sparse")])) / tot(d[key][(c, "sparse")]) for c in CONFIGS]
            ax.bar([x + off for x in xs], ys, width=0.38, color=COLOR[m], label=f"{MODE_VI[m]} so với (1,1) sparse")
        ax.axhline(0, color=AXIS, lw=0.8)
        ax.set_title(title, fontsize=9, color=INK)
        ax.set_ylabel("chu kỳ so với (1,1)", color=INK_2)
        ax.yaxis.set_major_locator(plt.MultipleLocator(2))
        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: "0 %" if abs(v) < 1e-9 else f"{v:+.0f} %"))
    axes[1].set_xticks(xs)
    axes[1].set_xticklabels(labels, rotation=45, ha="right", fontsize=7.5, color=INK)
    handles, names = axes[0].get_legend_handles_labels()
    fig.legend(handles, names, loc="upper center", ncol=2, frameon=False, fontsize=8)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)


def figure_vivado(d, path):
    fig, ax = new_figure(9.6, 3.0)
    style_axes(ax, "x")
    order = [("sparse", "(1,1) sparse"), ("mixed", "(1,0) mới"), ("dense", "(0,0) dense")]
    ys = [2, 1, 0]
    for (m, name), y in zip(order, ys):
        v = d["viv"][m]
        ax.barh(y + 0.18, v["lut"], height=0.34, color=COLOR[m])
        ax.barh(y - 0.18, v["ff"], height=0.34, color=COLOR[m], alpha=0.55)
        ax.text(v["lut"] + 500, y + 0.18, f"{fmt(v['lut'])} LUT", va="center", fontsize=7.5, color=INK)
        ax.text(v["ff"] + 500, y - 0.18, f"{fmt(v['ff'])} FF", va="center", fontsize=7.5, color=INK_2)
    ax.set_yticks(ys)
    ax.set_yticklabels([n for _, n in order], color=INK)
    ax.set_xlim(0, 72000)
    ax.xaxis.set_major_formatter(plt.FuncFormatter(kfmt))
    ax.set_xlabel("sau place and route, ZU7EV, 4 ns (LUT: đậm, FF: nhạt)", color=INK_2)
    fig.tight_layout()
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)


# ---------------------------------------------------------------- document
def build():
    d = data()
    os.makedirs(OUT_DIR, exist_ok=True)
    figs = {k: os.path.join(OUT_DIR, f"{k}_2026-12-04.png") for k in
            ("so_0_pe_cu", "mang_pe", "pe_cu_moi", "pe_theo_khoi", "mot_luot", "so_0_ba_che_do", "mnist_3_che_do",
             "bang3_3_che_do", "vivado_3_che_do")}
    old_lines = 2497                             # hdl/PE.v at cba1714, its last version
    new_lines = rtl_lines(["pe_b.v", "pe_ctrl.v", "pe_iact_unit.v", "pe_wght_unit.v", "pe_mac_unit.v"])
    figure_array(figs["mang_pe"])
    figure_pe_old_new(figs["pe_cu_moi"], old_lines, new_lines)
    example = [17, 0, 0, 5, 9, 0, 3, 8]          # 8 positions, 3 zero activations
    figure_pe(figs["pe_theo_khoi"])
    figure_pass(figs["mot_luot"], example, 2)
    have_grid = all(d["grid"].get((s, w, a, m)) for s, _ in SHAPES for a in AZ for w in ("0", "0.8")
                    for m in ("sparse", "mixed"))
    have_old = all(d["grid"].get((s, w, a, m)) for s, _ in SHAPES for a in AZ for w in ("0", "0.4", "0.8")
                   for m in ("pev",)) and all(d["grid"].get((s, "0", a, "dense")) for s, _ in SHAPES for a in AZ)
    if have_old:
        figure_grid_old(d, figs["so_0_pe_cu"])
    if have_grid:
        figure_grid(d, figs["so_0_ba_che_do"])
    figure_mnist(d, figs["mnist_3_che_do"])
    figure_t3(d, figs["bang3_3_che_do"])
    figure_vivado(d, figs["vivado_3_che_do"])

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Times New Roman"
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    style.font.size = Pt(12)
    for section in doc.sections:
        section.left_margin = section.right_margin = Cm(2.2)
        section.top_margin = section.bottom_margin = Cm(2.0)
    title = doc.add_heading("BÁO CÁO TIẾN ĐỘ HẰNG TUẦN (LẦN 8)", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = sub.add_run("Độ thưa của weight và activation: nhược điểm của cách làm cũ, PE theo khối và chế độ mới "
                    "activation sparse + weight dense 8 bit")
    r.bold = True
    r.font.size = Pt(14)
    info = doc.add_paragraph()
    info.alignment = WD_ALIGN_PARAGRAPH.CENTER
    info.add_run(f"Người thực hiện: Nguyễn Ngọc Trường Phi\nNgày: {DATE} (tuần 27/11 – 04/12/2026; báo cáo trước: "
                 "27/11/2026)\nMã nguồn: github.com/DevFi-23/OpenEye_Customize (nhánh dev, public)").font.size = Pt(11)

    mn = d["mn"]
    b12 = d["b12"]
    t3, t3r = d["t3"], d["t3r"]
    viv = d["viv"]
    t3_tot = {m: sum(tot(t3[(c, m)]) for c in CONFIGS) for m, _ in MODES}
    t3r_tot = {m: sum(tot(t3r[(c, m)]) for c in CONFIGS) for m, _ in MODES}
    relu = {m: mn[("relu", m)] for m, _ in MODES}
    real_old, real_new = b12[("model_mnist_real_c1", "sparse")], b12[("model_mnist_real_c1", "mixed")]

    def t3_range(src, m, ref):
        v = [100.0 * (tot(src[(c, m)]) - tot(src[(c, ref)])) / tot(src[(c, ref)]) for c in CONFIGS]
        return min(v), max(v)

    # ---------------------------------------------------------------- 1
    doc.add_heading("1. Tóm tắt", level=1)
    bullets(doc, [
        "Có hai loại số 0: activation bằng 0 (sau ReLU: 43–87 % input của các layer sau layer đầu của MNIST) và weight bằng "
        "0 (chỉ 0,3–2,9 % ở weight đã huấn luyện, 2–5 % ở dữ liệu ngẫu nhiên). Thiết kế cũ có một cờ SPARSITY_EN cho cả hai, nên chỉ có (1,1) (nén cả hai) hoặc "
        "(0,0) (không nén gì). (1,1) trả 12 bit cho mỗi weight 8 bit và 5 word DMA cho mỗi hàng weight để bỏ qua những "
        "weight 0 gần như không có; (0,0) gửi weight gọn nhưng mất phần bỏ qua activation 0.",
        "Hướng đã làm trong tuần (đều được bạn đồng ý từng bước): tách cờ thành IACT_SPARSITY_EN / WGHT_SPARSITY_EN (S1); "
        "viết lại PE thành 4 khối theo toán hạng, pe_b, giống PE.v từng bit, không chậm hơn, cùng diện tích (S2); "
        "dùng pe_b làm PE duy nhất, xoá PE.v (D); bật chế độ mới (1,0): bỏ qua activation 0, weight dense 8 bit (S3).",
        f"Kết quả của (1,0) (cùng clock 250 MHz): MNIST đã huấn luyện, ReLU, {fmt(tot(relu['mixed']))} chu kỳ = "
        f"{num(us(tot(relu['mixed'])))} µs, {rel(tot(relu['mixed']), tot(relu['sparse']))} so với (1,1) và "
        f"{rel(tot(relu['mixed']), tot(relu['dense']))} so với (0,0); mạng Bảng 2 có ReLU (16 cấu hình) "
        f"{rel(t3r_tot['mixed'], t3r_tot['sparse'])} / {rel(t3r_tot['mixed'], t3r_tot['dense'])}; không ReLU "
        f"{rel(t3_tot['mixed'], t3_tot['sparse'])} / {rel(t3_tot['mixed'], t3_tot['dense'])}. Nạp weight giảm 40 % "
        f"ở mọi layer; lưu lượng DMA của mạng MNIST thật giảm "
        f"{num(100.0 * (dma_bytes(real_old) - dma_bytes(real_new)) / dma_bytes(real_old))} % "
        f"({fmt(dma_bytes(real_old))} → {fmt(dma_bytes(real_new))} byte).",
        f"Phần cứng (Vivado, ZU7EV, 4 ns): (1,0) {fmt(viv['mixed']['lut'])} LUT, {fmt(viv['mixed']['ff'])} FF, "
        f"{rel(viv['mixed']['lut'], viv['sparse']['lut'])} LUT so với (1,1), "
        f"{rel(viv['mixed']['lut'], viv['dense']['lut'])} so với (0,0); 250 MHz đạt (WNS +{num(viv['mixed']['wns'], 3)} ns).",
        "Kiểm chứng: hồi quy RTL 254/254 ở (1,0) và 254/254 ở cấu hình mặc định; cấu hình mặc định và dense giống hệt từng "
        "chu kỳ như trước tuần này (12 ca mốc, Bảng 3 dense) và giống hệt về phần cứng (Vivado).",
    ])

    # ---------------------------------------------------------------- 2
    doc.add_heading("2. Các trường hợp độ thưa của weight và activation", level=1)
    doc.add_heading("2.1. Bốn tổ hợp", level=2)
    para(doc, "Mỗi toán hạng được lưu trong PE ở dạng nén (sparse: chỉ giá trị khác 0, kèm thông tin vị trí) hoặc dạng "
              "đầy đủ (dense). Ký hiệu (IACT_SPARSITY_EN, WGHT_SPARSITY_EN). Activation và weight được nén ở hai chỗ "
              "khác nhau và theo hai cách khác nhau (mục 2.2):")
    table(doc, ["Tổ hợp", "Activation tới PE / lưu trong PE", "Weight tới PE / lưu trong PE", "PE bỏ qua",
                "Trước tuần này", "Từ 03/12"], [
        ["(1,1) sparse", "tới PE: mọi giá trị, cả số 0 (slot 12 bit = 8 bit + 4 bit luôn 0); bộ ghi của PE bỏ số 0, lưu "
         "giá trị kèm nhãn vị trí 4 bit", "đã nén CSC sẵn từ Python: mỗi weight ≠ 0 là 8 bit + 4 bit số 0 bỏ qua; bộ "
         "ghi của PE dựng con trỏ cột (SPad địa chỉ weight)", "activation 0 và weight 0",
         "mặc định (FSM sparse của PE.v)", "mặc định, pe_b"],
        ["(0,0) dense", "mọi giá trị, 8 bit; lưu hết", "mọi weight, 8 bit, ⌈M0/2⌉ word mỗi cột", "không gì",
         "dựng được (FSM dense của PE.v)", "pe_b"],
        ["(1,0) mới", "như (1,1)", "như (0,0)", "activation 0", "không dựng được", "pe_b (bước S3)"],
        ["(0,1)", "như (0,0)", "như (1,1)", "weight 0", "không dựng được", "bị chặn (vô ích, xem 2.4)"],
    ], widths=[1.9, 4.0, 4.0, 2.1, 2.4, 2.2])
    para(doc, "Định dạng trên đường dữ liệu (cấu hình mặc định: 2 phép nhân mỗi PE, DMA 64 bit):")
    table(doc, ["", "(1,1)", "(1,0)", "(0,0)"], [
        ["Word activation tới PE", "24 bit = 2 × (8 + 4), 4 bit luôn 0", "24 bit = 2 × (8 + 4), 4 bit luôn 0",
         "16 bit = 2 × 8"],
        ["Word weight tới PE", "24 bit = 2 × (8 + 4)", "16 bit = 2 × 8", "16 bit = 2 × 8"],
        ["Hàng bộ đệm weight trên chip", "288 bit = 5 word DMA", "192 bit = 3 word DMA", "192 bit = 3 word DMA"],
        ["SPad weight của PE", "dữ liệu 192 × 24 bit + địa chỉ 64 ô", "dữ liệu 192 × 16 bit", "dữ liệu 192 × 16 bit"],
        ["Số beat của một lượt", "Σ word của cột các activation ≠ 0", "(số activation ≠ 0) × ⌈M0/2⌉",
         "(mọi activation) × ⌈M0/2⌉"],
    ], widths=[4.2, 4.2, 4.2, 4.0])

    doc.add_heading("2.2. Activation và weight được nén và lưu thế nào; CSC là gì", level=2)
    para(doc, "Trong một PE, mỗi lượt tính một khối nhỏ của phép tích chập: tối đa 16 activation và M0 filter. Các "
              "activation của lượt được đánh chỉ số 0, 1, 2 … theo thứ tự đến (C0 channel của vị trí đầu, rồi C0 channel của "
              "vị trí kế …). Weight của PE là một ma trận M0 hàng (filter) × 16 cột: cột i chứa weight của mọi filter cho "
              "activation chỉ số i. PE duyệt các activation; với mỗi activation khác 0, nó đọc cả cột weight tương ứng và "
              "cộng activation × weight vào psum của từng filter. Mỗi toán hạng có hai SPad trong PE: SPad dữ liệu (các giá "
              "trị) và SPad địa chỉ (cho biết các giá trị được chia nhóm thế nào). Dưới đây là cách mỗi toán hạng được nén và "
              "lưu, với ví dụ chạy bằng chính bộ mã hoá của dự án và mô hình chu kỳ của bộ ghi (khớp RTL từng lần ghi).")

    doc.add_heading("Activation (chế độ sparse)", level=3)
    c0 = 2
    a_data, a_addr = iact_store(example, c0)
    bullets(doc, [
        "Không nén trước: DMA chở activation 8 bit; các layer sau do chip ghi ngược vào bộ đệm activation. Bộ chuyển đổi "
        "(iact_stream_constructor) gửi mọi giá trị, cả số 0, tới PE trong slot 12 bit (4 bit thêm luôn bằng 0).",
        "Bộ ghi trong PE (data_pipeline_iact) đếm chỉ số i của từng giá trị khi nhận. Giá trị khác 0 được ghi vào SPad dữ "
        "liệu thành một ô {nhãn = i (4 bit), giá trị (8 bit)}; giá trị 0 bị bỏ. Sau mỗi nhóm C0 giá trị, bộ ghi ghi vào SPad "
        "địa chỉ số ô đã lưu tới lúc đó.",
        "Khi tính (pe_iact_unit): N = ô cuối của SPad địa chỉ là số activation khác 0 của lượt; bộ đọc đọc ô 0 … N − 1 của "
        "SPad dữ liệu, mỗi chu kỳ một ô, và đưa ra token {giá trị, cột = nhãn, last}.",
    ])
    table(doc, ["Chỉ số i trong lượt"] + [str(i) for i in range(len(example))], [
        ["Giá trị nhận được"] + [str(v) for v in example],
        ["Nhóm (C0 = 2)"] + [str(i // c0) for i in range(len(example))],
        ["Lưu vào SPad dữ liệu"] + [f"ô {next(k for k, (j, _) in enumerate(a_data) if j == i)}" if v else "bỏ"
                                    for i, v in enumerate(example)],
    ], widths=[4.0] + [1.5] * len(example))
    table(doc, ["SPad", "Nội dung (theo địa chỉ 0, 1, 2 …)", "Ý nghĩa"], [
        ["Dữ liệu iact (16 ô × 12 bit)", ", ".join(f"{{{j} | {v}}}" for j, v in a_data),
         f"{len(a_data)} giá trị khác 0, mỗi giá trị kèm chỉ số của nó trong lượt (= cột weight)"],
        ["Địa chỉ iact (1 ô mỗi nhóm C0)", ", ".join(str(x) for x in a_addr),
         f"số giá trị đã lưu sau mỗi nhóm; ô cuối = N = {a_addr[-1]}"],
    ], widths=[4.0, 6.2, 6.4])

    doc.add_heading("Weight (chế độ CSC)", level=3)
    m0 = 6
    cols = [[5, 0, 0, -3, 0, 7], [1, 2, 3, 4, 5, 6], [0, 0, 0, 0, 0, 9], [0, 0, 0, 0, 0, 0]]
    w_words, w_addr, filler = wght_store(cols, m0)
    zeros = sum(v == 0 for c in cols for v in c)
    bullets(doc, [
        "Nén trước khi chạy, trong Python (conv_wght_encoding.encode_columns), từng cột riêng: mỗi weight khác 0 thành một "
        "ô (giá trị 8 bit, overhead 4 bit = số weight 0 bỏ qua trước nó trong cột). Dãy hơn 15 số 0 được cắt bằng ô (0, "
        "15); cột toàn 0 vẫn có một ô (0, M0 − 1) để PE biết cột đã hết. Mỗi word 24 bit chứa 2 ô; cột có số ô lẻ được đệm "
        "ô (0, 0), nên mọi cột bắt đầu ở đầu một word. Không được có word toàn 0 (bộ ghi bỏ qua nó). Khối weight của mỗi PE "
        "có độ dài cố định (⌈số weight / 2⌉ word), phần dư điền word FILLER (0, 0)(0, 1).",
        "Luồng DMA, bộ đệm weight và router chở nguyên các word đã nén (24 bit, 5 word DMA mỗi hàng bộ đệm).",
        "Bộ ghi trong PE (data_pipeline_wght) ghi từng word vào SPad dữ liệu weight (RAMB18) theo thứ tự. Đồng thời nó đếm "
        "vị trí filter trong cột: mỗi ô cộng overhead + 1; khi đủ M0 thì cột kết thúc và nó ghi vào SPad địa chỉ số word "
        "đã nhận, tức con trỏ cuối cột. Cột c là các word [A[c − 1], A[c]) (cột 0: [0, A[0])).",
        "Khi tính (pe_wght_unit): với activation có cột c, tầng F đọc A[c − 1] và A[c] từ SPad địa chỉ, tầng E đọc lần lượt "
        "các word của cột. Vị trí filter bắt đầu từ 0; với mỗi ô, filter = vị trí + overhead, sau đó vị trí + 1. Filter là "
        "địa chỉ psum của làn MAC; ô đệm có giá trị 0 nên nhân vào không đổi gì.",
    ])
    para(doc, f"Ví dụ: PE có M0 = {m0} filter và 4 cột (activation chỉ số 0 … 3), {zeros} / {len(cols) * m0} weight bằng 0:")
    table(doc, ["Cột (chỉ số activation)", "Weight của filter 0 … 5", "Ô CSC của cột"], [
        [str(c), ", ".join(sv(v) for v in col), " ".join(f"({sv(v)}, {o})" for v, o in
                                                         project_module("conv_wght_encoding").column_entries(col))]
        for c, col in enumerate(cols)], widths=[3.4, 5.4, 7.8])
    rows = []
    bounds = [0] + w_addr
    for k, w in enumerate(w_words):
        col = next((c for c in range(len(cols)) if bounds[c] <= k < bounds[c + 1]), None)
        is_filler = tuple(tuple(e) for e in w) == tuple(tuple(e) for e in filler) and col is None
        rows.append([str(k), f"({sv(w[0][0])}, {w[0][1]})", f"({sv(w[1][0])}, {w[1][1]})",
                     f"cột {col}" if col is not None else ("FILLER" if is_filler else "")])
    table(doc, ["Word (= địa chỉ SPad dữ liệu)", "Ô 0 (giá trị, overhead)", "Ô 1", "Thuộc"], rows,
          widths=[4.0, 4.2, 4.2, 4.2])
    table(doc, ["SPad", "Nội dung", "Ý nghĩa"], [
        ["Dữ liệu weight (RAMB18, 24 bit mỗi word)", f"{len(w_words)} word như bảng trên",
         f"{len(w_words)} × 24 = {len(w_words) * 24} bit dù {round(100 * zeros / (len(cols) * m0))} % weight bằng 0: khối "
         f"có độ dài cố định, phần dư là FILLER"],
        ["Địa chỉ weight (1 ô mỗi cột)", ", ".join(str(x) for x in w_addr) + " (các ô sau thuộc FILLER)",
         "con trỏ cuối cột: " + "; ".join(f"cột {c} = word [{bounds[c]}, {bounds[c + 1]})" for c in range(len(cols)))],
    ], widths=[4.4, 4.4, 7.8])
    para(doc, "Đọc lại cột 0: word 0 – 1. (5, 0): filter 0 + 0 = 0; (−3, 2): vị trí 1, filter 1 + 2 = 3; (7, 1): vị trí 4, "
              "filter 4 + 1 = 5; ô đệm (0, 0): filter 6, giá trị 0. Đúng là 5, 0, 0, −3, 0, 7. Script tạo báo cáo giải mã "
              "lại cả 4 cột từ hai SPad và so với ma trận gốc.")

    doc.add_heading("Chế độ dense", level=3)
    dense_words = [[col[2 * k] if 2 * k < m0 else 0, col[2 * k + 1] if 2 * k + 1 < m0 else 0]
                   for col in cols for k in range((m0 + 1) // 2)]
    bullets(doc, [
        "Activation dense ((0,0)): bộ ghi lưu mọi giá trị 8 bit theo thứ tự, không nhãn, không SPad địa chỉ; giá trị ở ô i "
        "có cột i.",
        f"Weight dense ((1,0) và (0,0)): mỗi word 16 bit chứa 2 weight 8 bit theo thứ tự filter, cả số 0; cột i luôn là "
        f"⌈M0/2⌉ word bắt đầu ở word i × ⌈M0/2⌉, nên không cần SPad địa chỉ. Cùng ví dụ: {len(dense_words)} word × 16 bit "
        f"= {len(dense_words) * 16} bit, cột 1 = word 3 … 5: "
        + " ".join(f"[{sv(a)}, {sv(b)}]" for a, b in dense_words[3:6]) + f" (CSC: {len(w_words) * 24} bit).",
    ])

    doc.add_heading("So sánh và CSC là gì", level=3)
    table(doc, ["", "Activation (sparse)", "Weight (CSC)"], [
        ["Hình dạng trong một lượt", "một vectơ: 1 giá trị mỗi chỉ số", "một ma trận: M0 giá trị (1 mỗi filter) mỗi cột"],
        ["PE cần biết", "giá trị có chỉ số nào, để tìm cột weight", "mỗi giá trị thuộc filter nào (địa chỉ psum) và mỗi "
         "cột bắt đầu / kết thúc ở đâu"],
        ["Thông tin kèm mỗi giá trị", "chỉ số tuyệt đối trong lượt, 4 bit (0–15)", "khoảng cách tới giá trị trước = số "
         "weight 0 bỏ qua, 4 bit (M0 tới 32 filter, bằng số ô SPad psum; 4 bit không chứa nổi chỉ số filter)"],
        ["SPad dữ liệu", "1 giá trị mỗi ô, 12 bit", "2 giá trị mỗi word, 24 bit"],
        ["SPad địa chỉ", "số giá trị đã lưu sau mỗi nhóm C0", "word cuối của mỗi cột"],
        ["Nén ở đâu, khi nào", "trong PE, lúc chạy (bộ ghi bỏ số 0 khi nhận)", "Python, trước khi chạy; bộ ghi chỉ dựng "
         "con trỏ cột"],
        ["Vì sao ở đó", "activation chỉ có lúc chạy (input từ DMA, các layer sau do chip ghi ngược sau ReLU)",
         "weight cố định, biết trước; nén một lần trong phần mềm"],
    ], widths=[3.6, 6.4, 6.6])
    para(doc, "CSC (Compressed Sparse Column) là cách lưu ma trận thưa theo từng cột: chỉ giữ giá trị khác 0, mỗi giá trị "
              "kèm chỉ số hàng, và một mảng con trỏ cho biết mỗi cột nằm ở đâu trong dãy giá trị. Eyeriss v2 (mà OpenEye "
              "theo) dùng CSC cho cả hai toán hạng, và cả hai ở đây đều có đủ ba phần (giá trị, chỉ số, SPad địa chỉ = con "
              "trỏ). Khác nhau ở chỗ nén (PE lúc chạy / Python trước khi chạy) và cách lưu chỉ số (tuyệt đối / khoảng cách).")
    bullets(doc, [
        "Giá của CSC: mỗi weight còn lại mang thêm 4 bit (12 thay vì 8). Nó chỉ có lợi khi phần weight bằng 0 đủ lớn: "
        "12 × (1 − z) < 8 khi z > 1/3. Hơn nữa, trong cài đặt hiện tại khối weight của mỗi PE có độ dài cố định "
        "(⌈số weight / 2⌉ word, phần dư điền ô FILLER), nên nén CSC không làm luồng DMA ngắn đi: số 0 chỉ giúp PE bỏ qua "
        "phép nhân, còn băng thông vẫn trả 12 bit cho mỗi ô. Với weight thật (0,3–5 % số 0), đó là lý do (1,0) bỏ nén "
        "weight.",
        "Bỏ qua activation 0 không cần gửi gì thêm: bộ ghi của PE nhận giá trị đầy đủ và tự bỏ số 0, nên phần lợi (ít "
        "phép nhân) không tốn băng thông DMA. DMA chở activation 8 bit ở mọi chế độ (nạp ảnh 784 điểm: 100 word ở cả "
        "(1,1) và (0,0)); chỉ trên chip, từ bộ đệm activation tới PE, mỗi giá trị mới được mở thành slot 12 bit. Đó là "
        "phần (1,0) giữ lại.",
        "Phát hiện khi viết mục này: 4 bit thêm của mỗi slot activation luôn bằng 0 trên đường tới PE "
        "(iact_stream_constructor không bao giờ ghi vào; data_pipeline_iact chỉ lưu 8 bit giá trị và tự tạo nhãn vị "
        "trí). Vậy "
        "word activation 24 bit và 4 RAMB36 thêm ở bộ đệm activation của (1,1) / (1,0) không mang thông tin; gửi "
        "activation 8 bit như (0,0) mà PE vẫn bỏ số 0 được là một bước tối ưu có thể làm sau (cần sửa RTL, cần đồng ý).",
    ])

    doc.add_heading("2.3. Mức số 0 ở các case hiện tại", level=2)
    para(doc, "Tỉ lệ số 0 ở input (activation) và ở weight của từng layer tính toán, đếm trên dữ liệu thật của mỗi lần "
              "chạy (profiler ghi lại trong profile.json). Weight giống nhau ở cả ba chế độ (cùng model, cùng seed).")
    rows = []
    mixed_relu = mn[("relu", "mixed")]
    for a, aname in ACTS:
        p = mn[(a, "sparse")]
        layers = [l for l in p["layers"] if not l["info"]["name"].startswith("Pool")]
        wl = [l for l in mixed_relu["layers"] if not l["info"]["name"].startswith("Pool")]
        rows.append([f"MNIST đã huấn luyện, {aname}"] +
                    [f"{num(zero_share(l, 'input'), 1)} % / {num(zero_share(w, 'weights'), 1)} %" for l, w in zip(layers, wl)])
    tp = t3[("paper_cr2_x4_y3", "mixed")]
    tr = t3r[("paper_cr2_x4_y3", "mixed")]
    for name, p in (("Mạng Bảng 2, dữ liệu paper", tp), ("Mạng Bảng 2 có ReLU", tr)):
        layers = [l for l in p["layers"] if not l["info"]["name"].startswith("Pool")]
        rows.append([name] + [f"{num(zero_share(l, 'input'), 1)} % / {num(zero_share(l, 'weights') or 0, 1)} %"
                              for l in layers[:4]])
    real = [l for l in real_new["layers"] if not l["info"]["name"].startswith("Pool")]
    rows.append(["Ca mốc model_mnist_real_c1 (dữ liệu ngẫu nhiên)"] +
                [f"{num(zero_share(l, 'input'), 1)} % / {num(zero_share(l, 'weights') or 0, 1)} %" for l in real])
    table(doc, ["Case (input / weight bằng 0)", "Conv 1", "Conv 2", "Conv 3", "Dense"], rows,
          widths=[5.2, 2.8, 2.8, 2.8, 2.8])
    para(doc, "Các layer: MNIST Conv 28×28×1→32, 14×14×32→64, 7×7×64→64, Dense 3136→10; mạng Bảng 2 Conv 28×28×1→16, "
              "14×14×16→32, 7×7×32→32, Dense 1568→32 (+ Dense 32→10). 9 ca mốc một layer dùng dữ liệu ngẫu nhiên khác 0 "
              "(0 % / 0 %).")
    def later_zeros(p, what="input"):
        v = [zero_share(l, what) for l in p["layers"][1:] if not l["info"]["name"].startswith("Pool")]
        return [x for x in v if x is not None]

    relu_z = later_zeros(mn[("relu", "sparse")]) + later_zeros(tr)
    other_z = [z for a, _ in ACTS[1:] for z in later_zeros(mn[(a, "sparse")])]
    wz_trained = [zero_share(l, "weights") for l in mixed_relu["layers"] if zero_share(l, "weights") is not None]
    wz_random = [z for c in ("model_mnist16_c2", "model_mnist_real_c1", "model_mnist_real_c2")
                 for z in [zero_share(l, "weights") for l in b12[(c, "mixed")]["layers"]] if z] + \
                [z for z in [zero_share(l, "weights") for l in tp["layers"]] if z]
    inp0 = mixed_relu["layers"][0]["info"]["input"]
    bullets(doc, [
        f"Activation bằng 0 chỉ nhiều khi có ReLU: {num(min(relu_z), 0)}–{num(max(relu_z), 0)} % ở input các layer sau "
        f"layer đầu (MNIST ReLU, mạng Bảng 2 có ReLU). Leaky ReLU, SiLU, hard-swish chỉ còn {num(min(other_z), 0)}–"
        f"{num(max(other_z), 0)} % (số 0 do lượng tử hoá và padding). Input của layer đầu không có số 0: ảnh đã chuẩn hoá "
        f"(0,1307 / 0,3081) nên nền thành giá trị âm ({inp0['negatives']} / {inp0['values']} điểm).",
        f"Weight bằng 0 luôn ít: {num(min(wz_trained), 1)}–{num(max(wz_trained), 1)} % ở model đã huấn luyện, "
        f"{num(min(wz_random), 1)}–{num(max(wz_random), 1)} % ở dữ liệu ngẫu nhiên (ca mốc nhiều layer, mạng Bảng 2; "
        "layer Dense 0 %). Chỉ model đã prune mới có nhiều weight 0; dự án chưa có model nào như vậy.",
    ])

    doc.add_heading("2.4. Số 0 làm thay đổi gì: đo trên lưới số 0 (PE cũ)", level=2)
    para(doc, "Mỗi layer của mạng Bảng 2 chạy riêng, với tỉ lệ số 0 của input và của weight đặt trước (0–80 %, cùng seed: "
              "tỉ lệ lớn hơn làm 0 thêm vị trí, giữ nguyên các vị trí cũ), CR 2 X 4 Y 3, với PE cũ (PE.v) ở hai chế độ cũ "
              "(đo 20/11, doc/perf/zero_grid_2026-11-20). So sánh với chế độ mới: mục 6.5.")
    if have_old:
        doc.add_picture(figs["so_0_pe_cu"], width=Cm(16.5))
        caption(doc, "Hình 1. PE cũ: tổng chu kỳ của từng layer theo tỉ lệ activation bằng 0; (1,1) sparse ở 0, 40 và 80 % "
                     "weight bằng 0, (0,0) dense (không đổi theo số 0). Vùng đỏ: (1,1) với weight như model thật (gần như "
                     "không có số 0) chậm hơn (0,0). Ở layer Dense ba đường (1,1) trùng nhau. Trục tung không bắt đầu từ 0.")
        g = d["grid"]
        names = dict(SHAPES)
        grow, cross, diff0 = [], {}, {}
        for s_, sname in SHAPES:
            dn = tot(g[(s_, "0", "0", "dense")])
            vals = [sname, fmt(dn)]
            for w in ("0", "0.4", "0.8"):
                vals.append(f"{fmt(tot(g[(s_, w, '0', 'pev')]))} → {fmt(tot(g[(s_, w, '0.8', 'pev')]))}")
            wins = [a for a in AZ if tot(g[(s_, "0", a, "pev")]) < dn]
            cross[sname] = wins[0] if wins else None
            vals.append(f"từ {int(float(wins[0]) * 100)} %" if wins else "không lần nào")
            grow.append(vals)
            sp, de = g[(s_, "0", "0", "pev")], g[(s_, "0", "0", "dense")]
            diff0[sname] = (tot(sp) - tot(de), ph(sp, "load_wght") - ph(de, "load_wght"),
                            ph(sp, "compute") - ph(de, "compute"), tot(de))
        table(doc, ["Layer", "(0,0)", "(1,1), weight 0 %: act 0 → 80 %", "(1,1), weight 40 %", "(1,1), weight 80 %",
                    "(1,1) nhanh hơn (0,0) khi activation 0"], grow, widths=[3.0, 1.5, 3.1, 2.8, 2.8, 3.4],
              align_right=(1, 2, 3, 4))
        w40_beats = [names[s_] for s_, _ in SHAPES
                     if tot(g[(s_, "0.4", "0", "pev")]) < tot(g[(s_, "0", "0", "dense")])]
        bullets(doc, [
            "(0,0) dense: số chu kỳ không đổi theo số 0 (mọi activation, mọi weight đều được tính). Sau ReLU, input của các "
            "layer có 11–87 % activation bằng 0 (mục 2.3), nhưng chế độ này không lợi gì từ đó.",
            "(1,1) sparse với weight như model thật (gần như không có số 0): khi activation ít số 0, nó chậm hơn (0,0) ở "
            "cả 4 layer: " + "; ".join(f"{n} {rel(dt + de_, de_)} ({sgn(lw)} nạp weight, {sgn(cp)} tính)"
                                        for n, (dt, lw, cp, de_) in diff0.items())
            + ". Phần chênh chủ yếu là nạp weight 12 bit (5 thay vì 3 word DMA mỗi hàng); weight 0 hiếm nên CSC gần như "
            "không bớt được phép nhân nào.",
            "Nó chỉ nhanh hơn (0,0) khi activation bằng 0 đủ nhiều: "
            + "; ".join(f"{n} từ {int(float(a) * 100)} %" if a is not None else f"{n} không lần nào"
                        for n, a in cross.items())
            + ". Ở layer Dense, (1,1) gửi weight dạng raw 12 bit và không bỏ qua weight 0, nên ba đường của nó trùng "
            "nhau.",
            "Weight bằng 0 chỉ giúp (1,1) ở các layer Conv và chỉ khi rất nhiều: với 40 % weight bằng 0, (1,1) đã nhanh hơn "
            f"(0,0) ở {', '.join(w40_beats) or 'không layer nào'} ngay cả khi activation không có số 0. Nhưng weight thật "
            "chỉ có 0,3–5 % số 0 (mục 2.3), nên phần này hầu như không dùng được.",
            "Tóm lại, với dữ liệu thật (activation nhiều số 0, weight rất ít số 0), không chế độ cũ nào hợp: (0,0) bỏ phí "
            "số 0 của activation, (1,1) trả giá nạp weight 12 bit cho những weight 0 không có. Đó là lý do làm chế độ (1,0) "
            "(mục 4, 5); so sánh trên cùng lưới ở mục 6.5.",
            "(0,1) (bỏ qua weight 0, tính mọi activation) không được làm: với weight thật nó nạp weight như (1,1) (12 bit) "
            "nhưng tính như (0,0), nên chậm hơn cả hai.",
        ])
    else:
        para(doc, "(Thiếu số liệu lưới số 0 ngày 20/11.)")

    # ---------------------------------------------------------------- 3
    doc.add_heading("3. Nhược điểm của cách làm cũ", level=1)
    rs, rd = relu["sparse"], relu["dense"]
    bullets(doc, [
        f"Một cờ cho hai toán hạng. (1,1) nén cả weight: mỗi weight 8 bit mang thêm 4 bit đếm số 0 (+50 % bit), mỗi hàng "
        f"bộ đệm weight 288 bit = 5 word DMA thay vì 3. Ở MNIST ReLU (ảnh 0), nạp weight chiếm "
        f"{fmt(ph(rs, 'load_wght'))} / {fmt(tot(rs))} chu kỳ ({num(100.0 * ph(rs, 'load_wght') / tot(rs))} %), trong khi "
        "weight 0 chỉ 0,3–3 %: bỏ qua chúng lợi 0–26 chu kỳ cả mạng (đo 20/11).",
        f"(0,0) gửi weight gọn ({fmt(ph(rd, 'load_wght'))} chu kỳ nạp, −40 %) nhưng tính mọi activation: tính toán "
        f"{fmt(ph(rd, 'compute'))} so với {fmt(ph(rs, 'compute'))} chu kỳ của (1,1) "
        f"({rel(ph(rd, 'compute'), ph(rs, 'compute'))}); cả mạng {rel(tot(rd), tot(rs))}. Không có tổ hợp nào lấy được "
        "cả hai phần lợi.",
        "PE cũ (PE.v, 2.497 dòng) có hai FSM riêng (sparse khoảng 740 dòng, dense khoảng 430 dòng) trùng nhau phần lớn. "
        "Thêm tổ hợp thứ ba nghĩa là chép một FSM nữa. Khi viết lại tuần này, phép so cạnh nhau còn tìm ra 4 lỗi chỉ có "
        "ở PE.v: #52 (PARALLEL_MACS = 4 bật psum sớm 1 chu kỳ), #54 (lượt 15 activation sparse, bộ đếm 4 bit tràn, PE "
        "treo), #55 (dense M0 = 1 treo), #56 (dense, lượt 1 activation, M0 ≥ 9: 1–3 filter cuối sai), và chu kỳ trống sau "
        "cột weight 1 word (bước S2.0).",
        f"Diện tích: phần nén weight cần SPad địa chỉ weight, bộ giải mã CSC và đường 12 bit. Vivado (cùng PE pe_b): "
        f"(1,1) {fmt(viv['sparse']['lut'])} LUT so với (0,0) {fmt(viv['dense']['lut'])} "
        f"({rel(viv['sparse']['lut'], viv['dense']['lut'])}); với PE.v cũ (1,1) là {fmt(viv['fix51']['lut'])} LUT.",
    ])

    # ---------------------------------------------------------------- 4
    doc.add_heading("4. Hướng đã làm", level=1)
    para(doc, "Kế hoạch (doc/experiments/2026-11-30_split_sparsity_en.md) chọn hai quyết định: hai tham số dựng riêng "
              "(T1, không chọn theo layer lúc chạy vì phải giữ phần cứng cho cả hai định dạng) và viết lại PE thành các khối "
              "theo toán hạng (P-B, không vá thêm nhánh vào FSM sparse). Các bước, mỗi bước có điểm kiểm và được đồng ý "
              "riêng:")
    table(doc, ["Bước", "Ngày", "Nội dung", "Kiểm chứng"], [
        ["S1", "30/11", "IACT_SPARSITY_EN / WGHT_SPARSITY_EN ở mọi nơi ngoài PE (RTL top, cluster, Python, file .vh)",
         "giống hệt từng chu kỳ: hồi quy 254, 12 ca mốc, Bảng 3 × 3"],
        ["S2.0", "01/12", "Đo thời gian bên trong lượt của PE.v (chu kỳ trống sau cột 1 word)", "không sửa RTL"],
        ["S2.1–2.3", "01/12", "Ba khối pe_mac_unit, pe_iact_unit, pe_wght_unit, mỗi khối có test riêng",
         "22 + 16 + 8 test, 29 / 29 bản sai cố ý bị bắt"],
        ["S2.4", "01/12", "pe_ctrl + pe_b (cùng cổng với PE.v)", "so cạnh nhau với PE.v 12/12, mô hình psum"],
        ["S2.5", "01/12", "Cả hệ thống chạy với pe_b", "hồi quy 254/254, 144 dòng mốc 0 thay đổi"],
        ["S2.6", "01/12", "Vivado với pe_b", "LUT −0,4 %, FF +5 %, BRAM như cũ, 250 MHz"],
        ["D", "02/12", "pe_b là PE duy nhất, xoá PE.v; bench pe_b so với mô hình thay bench so cạnh nhau",
         "unit 662, lint 0 mới, test cũ của upstream 55/66 (PE.v 49/67)"],
        ["S3", "02–03/12", "Bật (1,0) trong pe_b (khoảng 40 dòng RTL ở 4 file), Python nhận (1,0)",
         "bench 18/18, 6/6 bản sai cố ý, hồi quy 254/254 ở (1,0) và mặc định, Vivado"],
    ], widths=[1.4, 1.6, 8.0, 5.6])

    # ---------------------------------------------------------------- 5
    doc.add_heading("5. Giải thích chi tiết hướng mới", level=1)
    doc.add_heading("5.1. Cấu trúc PE trước và sau", level=2)
    para(doc, "Mảng PE không đổi. Chip vẫn gồm 2 × 2 cluster; mỗi cluster có GLB, các router (activation, weight, psum) "
              "và một lưới PE 4 cột × 3 hàng (PE_cluster.v), tổng 48 PE, theo dataflow của Eyeriss v2. Bước D chỉ đổi "
              "module được dựng ở mỗi ô của lưới, từ PE.v sang pe_b; pe_b có đúng cổng và tham số của PE.v, nên lưới, "
              "router và các đường nối giữa PE giữ nguyên (báo cáo Vivado vẫn có đủ 48 instance gen_X[i].gen_Y[j].pe).")
    doc.add_picture(figs["mang_pe"], width=Cm(16.5))
    caption(doc, "Hình 2. Mảng PE (một cluster): weight vào theo hàng, activation qua router và mỗi PE chọn nguồn, psum "
                 "cộng dồn theo cột. Chỉ nội dung của từng ô thay đổi.")
    bullets(doc, [
        "Weight: mỗi hàng PE nhận một làn weight riêng; ở (1,0) làn hẹp lại 24 → 16 bit (2 weight 8 bit, không còn 4 bit "
        "đếm số 0). Đây là thay đổi duy nhất nhìn thấy từ phía mảng.",
        "Activation: router iact đưa activation tới các PE; mỗi PE chọn nguồn bằng iact_select, nên một activation có "
        "thể tới nhiều PE cùng lúc (multicast). Không đổi.",
        "Psum: PE hàng dưới đẩy psum lên PE hàng trên (gen_Y[j] → gen_Y[j−1]), PE trên cùng ra router psum; mỗi PE cộng "
        "psum đến với psum của mình khi đọc ra. Không đổi.",
    ])
    para(doc, "Phần thay đổi là bên trong một ô PE:")
    doc.add_picture(figs["pe_cu_moi"], width=Cm(16.5))
    caption(doc, "Hình 3. Bên trong một PE: PE.v (trái) và pe_b (phải). Cùng bộ ghi, cùng số SPad và cùng kích thước "
                 "SPad; khác ở cách điều khiển.")
    vf, vs_, vm_ = viv["fix51"], viv["sparse"], viv["mixed"]
    s_old = pe_path_slack("2026-12-01_route4ns_default_zu7ev")
    s_new = pe_path_slack("2026-12-01_route4ns_peb_zu7ev")
    s_mix = pe_path_slack("2026-12-02_route4ns_mixed_zu7ev")
    table(doc, ["", "Trước: PE.v (đến 02/12)", "Nay: pe_b (từ 02/12)"], [
        ["Vị trí trong mảng, cổng, tham số", "một ô của lưới 4 × 3 trong PE_cluster", "giống hệt (cùng cổng, cùng tham số)"],
        ["Tổ chức", f"1 module, {fmt(old_lines)} dòng", f"4 khối + module nối, 5 file, {fmt(new_lines)} dòng"],
        ["Bộ ghi, SPad", "data_pipeline_iact / _wght; SPad địa chỉ và dữ liệu iact, địa chỉ và dữ liệu weight (RAMB18), "
         "psum", "giữ nguyên các bộ ghi và các SPad (cùng số ô, cùng độ rộng như PE.v ở cùng chế độ); ở (1,0): SPad dữ liệu weight "
         "16 bit, không có SPad địa chỉ weight"],
        ["Điều khiển", "2 FSM (sparse ≈740 dòng, dense ≈460 dòng, chọn lúc dựng), 10 trạng thái (IDLE, LOADING_1–5, "
         "CALCULATING, WAIT_TO_SEND_PSUM, SEND_PSUM, EMPTY_PASS); FSM đặt trực tiếp mọi địa chỉ SPad và tín hiệu MAC ở "
         "từng chu kỳ", "1 FSM của lượt, 5 trạng thái (IDLE, RUN, WAIT, SEND, EMPTY), chỉ lo đầu / cuối lượt; trong lượt "
         "các khối tự chạy, nối bằng luồng token và beat có valid / ready"],
        ["Đọc activation", "trong FSM: LOADING_1–2, rồi next_iact trong CALCULATING", "pe_iact_unit: bộ đọc + FIFO 2 "
         "ô, 1 token mỗi chu kỳ"],
        ["Tìm cột weight (CSC)", "trong FSM: LOADING_2–5 đọc SPad địa chỉ, lấy trước cột kế trong CALCULATING; trống 1 chu "
         "kỳ sau cột 1 word", "tầng F (đọc SPad địa chỉ) chạy song song tầng E (đọc word), không có chu kỳ trống"],
        ["MAC, cộng psum", "trong từng FSM; FSM dense phải chép lại khối chuyển tiếp psum (lỗi #46)",
         "pe_mac_unit dùng chung cho mọi chế độ: ghi ở t + 2, chuyển tiếp khoảng cách 1 và 2"],
        ["Tổ hợp sparse / dense", "(1,1), (0,0); thêm tổ hợp = chép thêm một FSM", "(1,1), (0,0), (1,0): (1,0) là một "
         "nhánh trong pe_wght_unit và pe_ctrl, khoảng 40 dòng"],
        ["Chu kỳ", "mốc của các phép đo trước", "(1,1), (0,0): bằng PE.v, hoặc ít hơn ở chỗ PE.v có chu kỳ trống"],
        ["Kiểm thử", "test của upstream cho cả PE (49 / 67 PASS)", "test riêng từng khối (22 + 16 + 8) và bench cả PE "
         "với mô hình psum và mốc thời gian từng lượt (18); test của upstream 55 / 66"],
        ["Lỗi đã biết", "#52, #54, #55, #56 (tìm ra khi viết pe_b)", "không có trong các phép thử"],
        ["Mỗi PE (Vivado, sau tổng hợp)", f"(1,1): {fmt(round(vf['pe_lut']))} LUT, {fmt(round(vf['pe_ff']))} FF, 1 RAMB18",
         f"(1,1): {fmt(round(vs_['pe_lut']))} LUT, {fmt(round(vs_['pe_ff']))} FF, 1 RAMB18; (1,0): "
         f"{fmt(round(vm_['pe_lut']))} LUT, {fmt(round(vm_['pe_ff']))} FF"],
        ["Đường găng nhất qua PE (4 ns)", f"+{num(s_old, 3)} ns" if s_old is not None else "?",
         (f"(1,1): +{num(s_new, 3)} ns; (1,0): +{num(s_mix, 3)} ns" if s_new is not None and s_mix is not None else "?")],
        ["Cấu hình hỗ trợ", "SERIAL = 0 / 1, USE_DSP = 0 / 1", "SERIAL = 1, USE_DSP = 0 (bản FPGA; SERIAL = 0 chưa từng "
         "hoàn thiện)"],
    ], widths=[3.6, 6.4, 6.6])
    bullets(doc, [
        "Ý chính: PE.v gom việc đọc activation, tìm cột weight, MAC và điều khiển lượt vào một FSM lớn, nên mỗi thay đổi "
        "về định dạng (sparse / dense) đụng vào toàn bộ FSM. pe_b tách theo toán hạng: định dạng activation chỉ ảnh hưởng "
        "pe_iact_unit, định dạng weight chỉ ảnh hưởng pe_wght_unit, phần MAC và điều khiển lượt dùng chung. Vì vậy (1,0) "
        "chỉ cần thêm khoảng 40 dòng.",
        "Các khối nối bằng luồng có bắt tay, đọc trước được dữ liệu của bước kế trong lúc MAC chạy: đây là nền cho các "
        "bước tăng tốc S4 (lấy trước token đầu lượt, giữ weight trong RAMB18, đệm đôi SPad activation).",
        f"Giá phải trả ở (1,1): thêm {fmt(round(vs_['pe_ff'] - vf['pe_ff']))} FF mỗi PE (thanh ghi pipeline / bắt tay "
        "giữa các khối) và đường găng qua PE sát hơn (vẫn đạt 250 MHz); LUT gần như bằng.",
    ])
    doc.add_heading("5.2. pe_b ở chế độ (1,0)", level=2)
    doc.add_picture(figs["pe_theo_khoi"], width=Cm(16.5))
    caption(doc, "Hình 4. pe_b ở chế độ (1,0): 4 khối nối bằng luồng token và luồng beat.")
    bullets(doc, [
        "pe_iact_unit: bộ ghi (giữ nguyên của PE.v) bỏ các activation bằng 0 và gắn cho mỗi giá trị còn lại nhãn vị trí "
        "4 bit (vị trí trong lượt = chỉ số cột weight). Bộ đọc đọc SPad mỗi chu kỳ một ô vào FIFO 2 ô và đưa ra token "
        "{giá trị, vị trí, last}; với activation dense, token là mọi vị trí theo thứ tự.",
        "pe_wght_unit: nhận token, phát beat = một word weight (2 weight) kèm activation của token và địa chỉ psum của mỗi "
        "làn. Weight CSC: tầng F đọc SPad địa chỉ lấy đầu / cuối cột, tầng E đọc các word của cột, địa chỉ psum lấy từ 4 "
        "bit số 0 bỏ qua. Weight dense: cột của vị trí p là các word [p × ⌈M0/2⌉, (p+1) × ⌈M0/2⌉), địa chỉ psum = chỉ "
        "số filter (word k, làn j: 2k + j), làn vượt M0 bị tắt.",
        "pe_mac_unit: 2 bộ nhân và 2 bộ cộng; beat ở chu kỳ t ghi psum ở t + 2, nên một filter lặp lại trong 1–2 chu kỳ "
        "được chuyển tiếp thẳng từ bộ cộng (không đọc SPad cũ). Đọc ra: psum của PE + psum đến từ PE trước.",
        "pe_ctrl: một FSM của lượt thay cho hai FSM của PE.v; giữ đúng các mốc thời gian ra ngoài PE của PE.v ở (1,1) và "
        "(0,0), nên hệ thống chạy như với PE.v. Khác biệt duy nhất: pe_b không có chu kỳ trống sau cột weight 1 word, nên "
        "2 cấu hình Bảng 3 (CR 8 X 4) ít hơn 26 và 8 chu kỳ.",
    ])
    doc.add_heading("5.3. Chế độ (1,0): những gì thay đổi", level=2)
    bullets(doc, [
        "Ngoài PE: không sửa gì ở bước S3. Từ S1 mỗi chỗ dùng cờ đã đúng toán hạng: weight dùng làn 16 bit, hàng bộ đệm 192 "
        "bit, 3 word DMA mỗi hàng, bộ ghi weight dạng dense; activation giữ đường 12 bit có nhãn.",
        "pe_wght_unit: ở weight dense, PE.v / bản (0,0) đọc bằng một bộ đếm chạy liền qua cả lượt (vì mọi vị trí đều có "
        "token). Ở (1,0) chỉ activation khác 0 có token, nên mỗi token phải nhảy tới cột của mình: e_ptr ← vị trí × "
        "⌈M0/2⌉. Phép nhân này được ghi vào thanh ghi e_ptr trước, E đọc SPad từ thanh ghi ở chu kỳ sau: bộ nhân không "
        "nằm trên đường tới địa chỉ RAMB18 (đường găng nhất qua PE ở (1,0) vẫn dư 0,224 ns). Token kế tiếp được nhận vào E "
        "đúng chu kỳ đọc word cuối của cột, nên các cột nối nhau liền, không có chu kỳ trống.",
        "pe_ctrl: số beat của lượt phụ thuộc số activation khác 0, nên lượt kết thúc theo dữ liệu (WAIT ở chu kỳ sau beat "
        "cuối, như bản CSC). Đếm cố định N × ⌈M0/2⌉ beat chỉ còn dùng ở (0,0).",
        "Kiểm tra lúc dựng: (0,1) bị chặn ở PE_cluster.v, pe_b.v và Python; (1,1) và (0,0) cho ra đúng logic cũ (Vivado "
        "giống hệt từng con số).",
    ])
    doc.add_heading("5.4. Một lượt tính ở ba chế độ", level=2)
    para(doc, "Ví dụ: một lượt có 8 activation, 3 activation bằng 0 (vị trí 1, 2, 5), M0 = 4 filter (⌈M0/2⌉ = 2 word mỗi "
              "cột), weight không có số 0. Thời điểm theo các mốc mà bench test_pe_b.py kiểm ở mọi lượt:")
    doc.add_picture(figs["mot_luot"], width=Cm(16.5))
    caption(doc, "Hình 5. Beat của một lượt: (1,1) và (1,0) chỉ tính 5 activation khác 0, (0,0) tính cả 8.")
    sched = {m: pass_schedule(m, example, 2) for m, _ in MODES}
    table(doc, ["", "(1,1) sparse", "(0,0) dense", "(1,0) mới"], [
        ["Beat đầu (s = chu kỳ đầu lượt)", "s + 5 (đọc SPad địa chỉ cột)", "s + 2", "s + 4 (N từ SPad địa chỉ iact, rồi "
         "token, rồi e_ptr)"],
        ["Số beat", str(len(sched["sparse"][0])), str(len(sched["dense"][0])), str(len(sched["mixed"][0]))],
        ["Ready lên (WAIT)", "sau beat cuối (iact có thể sớm 1 chu kỳ)", "2 chu kỳ trước beat cuối", "sau beat cuối"],
        ["psum sẵn sàng", f"s + {sched['sparse'][2]}", f"s + {sched['dense'][2]}", f"s + {sched['mixed'][2]}"],
    ], widths=[4.2, 4.0, 3.6, 4.8])
    para(doc, "Với lượt nhiều activation và ít số 0 (dữ liệu Bảng 3 không ReLU), (1,0) bắt đầu muộn hơn (0,0) 2 chu kỳ "
              "mỗi lượt; đó là lý do 2 cấu hình CR 8 X 4 chậm hơn dense 0,5 % (mục 6.4). Với ReLU, phần bỏ qua activation 0 "
              "lớn hơn nhiều. Lấy trước token đầu lượt (bước S4) sẽ bỏ được 2 chu kỳ này.")
    doc.add_heading("5.5. Kiểm chứng", level=2)
    bullets(doc, [
        "Mức PE: bench test_pe_b.py (pe_b một mình, giao thức như cluster, weight từ bộ mã hoá của dự án) so mọi word đọc "
        "ra với mô hình psum Python và kiểm từng mốc thời gian của mọi lượt: 18/18 PASS ((1,1), (0,0), (1,0) × 6 seed; "
        "riêng (1,0) 178 lượt, 1.519 word). 6/6 bản RTL sai cố ý bị bắt (bỏ nhảy cột, sai đầu cột, đọc thẳng, không nạp "
        "e_ptr, kết thúc lượt theo số đếm, psum_select trễ).",
        "Mức hệ thống ((1,0)): hồi quy RTL 254/254, 12 ca mốc 12/12, MNIST 4 hàm 4/4 (phân loại đúng), Bảng 3 16/16, "
        "Bảng 3 có ReLU 16/16.",
        "Không đổi gì ở chế độ cũ: 12 ca mốc 144 dòng (pha, layer, chu kỳ, word DMA) 0 thay đổi; Bảng 3 dense 16/16 giống "
        "hệt; hồi quy mặc định 254/254; Vivado mặc định giống hệt pe_b của S2.6.",
    ])

    # ---------------------------------------------------------------- 6
    doc.add_heading("6. So sánh độ trễ, chu kỳ và băng thông", level=1)
    doc.add_heading("6.1. Cách so", level=2)
    bullets(doc, [
        "Chu kỳ: đếm trong mô phỏng RTL bởi profiler (chính xác từng chu kỳ, lặp lại được). Độ trễ = chu kỳ × 4 ns: cả bốn "
        "bản dựng so sánh đều đạt 250 MHz sau place and route (mục 6.6).",
        "Băng thông: số byte qua DMA cho một lần suy luận (word DMA × 8 byte; vào: cấu hình, activation, weight, bias, "
        "bảng; ra: kết quả), và băng thông trung bình = byte / độ trễ. Bộ nhớ lý tưởng (không chờ DDR).",
        "Cũ: (1,1) với PE.v (mốc 18/11, trước tuần này; pe_b ở (1,1) cho đúng các số đó, trừ 2 cấu hình Bảng 3 ít hơn "
        "26 và 8 chu kỳ) và (0,0). Mới: (1,0).",
    ])
    doc.add_heading("6.2. 12 ca mốc: (1,1) cũ so với (1,0)", level=2)
    rows = []
    for case, cname in CASES12:
        o, n = b12[(case, "sparse")], b12[(case, "mixed")]
        rows.append([cname, fmt(tot(o)), fmt(tot(n)), rel(tot(n), tot(o)), f"{num(us(tot(o)), 2)} → {num(us(tot(n)), 2)}",
                     f"{fmt(ph(o, 'load_wght'))} → {fmt(ph(n, 'load_wght'))}",
                     f"{fmt(dma_bytes(o))} → {fmt(dma_bytes(n))}", rel(dma_bytes(n), dma_bytes(o))])
    min_cp = min(100.0 * (ph(lb, "compute") - ph(la, "compute")) / ph(la, "compute")
                 for case, _ in CASES12 for la, lb in zip(b12[(case, "sparse")]["layers"], b12[(case, "mixed")]["layers"])
                 if ph(la, "compute"))
    table(doc, ["Case", "Chu kỳ (1,1)", "Chu kỳ (1,0)", "Thay đổi", "Độ trễ µs", "Nạp weight (chu kỳ)",
                "Byte DMA", "Thay đổi"], rows, widths=[3.6, 1.7, 1.7, 1.5, 2.3, 2.3, 2.5, 1.5],
          align_right=(1, 2, 3, 4, 5, 6, 7))
    para(doc, f"Mọi ca nhanh hơn. Nạp weight giảm đúng 40 % (5 → 3 word DMA mỗi hàng; DMA 32 bit: 33 %). Mạng MNIST thật "
              f"(dữ liệu ngẫu nhiên): {fmt(tot(real_old))} → {fmt(tot(real_new))} chu kỳ ({num(us(tot(real_old)))} → "
              f"{num(us(tot(real_new)))} µs), byte DMA {rel(dma_bytes(real_new), dma_bytes(real_old))}. Các pha khác (nạp "
              "activation, chuyển activation, ghi ngược, pooling, đọc kết quả) không đổi; tính toán giảm nhẹ (0 … "
              f"{pct(min_cp)}) vì lượt (1,0) có beat đầu ở s + 4, sớm hơn lượt CSC (s + 5) 1 chu kỳ.")
    doc.add_heading("6.3. MNIST đã huấn luyện (ảnh 0), 4 hàm kích hoạt, ba chế độ", level=2)
    doc.add_picture(figs["mnist_3_che_do"], width=Cm(16.5))
    caption(doc, "Hình 6. Chu kỳ theo pha: (1,0) có phần nạp weight của (0,0) và phần tính toán của (1,1).")
    rows = []
    for a, aname in ACTS:
        for m, mname in MODES:
            p = mn[(a, m)]
            rows.append([aname if m == "sparse" else "", mname, fmt(tot(p)), num(us(tot(p)), 1), fmt(ph(p, "load_wght")),
                         fmt(ph(p, "compute")), fmt(dma_bytes(p)), num(mbps(p), 0),
                         "" if m != "mixed" else f"{rel(tot(p), tot(mn[(a, 'sparse')]))} / {rel(tot(p), tot(mn[(a, 'dense')]))}"])
    table(doc, ["Hàm", "Chế độ", "Chu kỳ", "µs", "Nạp weight", "Tính toán", "Byte DMA", "MB/s", "(1,0) so với (1,1) / (0,0)"],
          rows, widths=[1.9, 2.0, 1.7, 1.1, 1.7, 1.7, 1.8, 1.2, 3.3], align_right=(2, 3, 4, 5, 6, 7, 8))
    bullets(doc, [
        f"ReLU: (1,0) nhanh nhất, {num(us(tot(relu['mixed'])))} µs so với {num(us(tot(relu['sparse'])))} µs (1,1) và "
        f"{num(us(tot(relu['dense'])))} µs (0,0).",
        "Leaky ReLU, SiLU, hard-swish: ít activation bằng 0 hơn, nên (1,0) gần (0,0) (−0,9 … −1,9 %) nhưng vẫn nhanh hơn "
        "(1,1) 7,5 %.",
        f"Băng thông: số byte DMA của (1,0) bằng (0,0) và ít hơn (1,1) "
        f"{num(100.0 * (dma_bytes(relu['sparse']) - dma_bytes(relu['mixed'])) / dma_bytes(relu['sparse']))} % "
        f"({fmt(dma_bytes(relu['sparse']))} → {fmt(dma_bytes(relu['mixed']))} byte, gần hết là weight). Băng thông trung "
        "bình (MB/s) thấp hơn (1,1) dù chạy nhanh hơn, tức (1,0) cần ít băng thông bộ nhớ hơn cho cùng việc.",
    ])
    doc.add_heading("6.4. Mạng Bảng 2, 16 cấu hình cluster / PE", level=2)
    doc.add_picture(figs["bang3_3_che_do"], width=Cm(16.5))
    caption(doc, "Hình 7. Chu kỳ của (0,0) và (1,0) so với (1,1), từng cấu hình (CR: hàng cluster, X / Y: kích thước mảng).")
    def share_range(cr, phase):
        v = [100.0 * ph(t3r[(c, "sparse")], phase) / tot(t3r[(c, "sparse")]) for c in CONFIGS if f"_cr{cr}_" in c]
        return f"{num(min(v), 0)}–{num(max(v), 0)} %"

    share_cr1_cp, share_cr1_lw = share_range(1, "compute"), share_range(1, "load_wght")
    share_cr8_cp, share_cr8_lw = share_range(8, "compute"), share_range(8, "load_wght")
    lo_s, hi_s = t3_range(t3r, "mixed", "sparse")
    lo_d, hi_d = t3_range(t3r, "mixed", "dense")
    lo_s0, hi_s0 = t3_range(t3, "mixed", "sparse")
    lo_d0, hi_d0 = t3_range(t3, "mixed", "dense")
    rows = []
    for name, src, tt in (("Không ReLU (dữ liệu paper)", t3, t3_tot), ("Có ReLU", t3r, t3r_tot)):
        for m, mname in MODES:
            byts = sum(dma_bytes(src[(c, m)]) for c in CONFIGS)
            rows.append([name if m == "sparse" else "", mname, fmt(tt[m]), num(us(tt[m]) / 1000.0, 2),
                         fmt(byts), "" if m == "sparse" else rel(tt[m], tt["sparse"]),
                         "" if m != "mixed" else rel(tt[m], tt["dense"])])
    table(doc, ["Mạng", "Chế độ", "Tổng chu kỳ 16 cấu hình", "Tổng ms", "Tổng byte DMA", "so với (1,1)", "so với (0,0)"],
          rows, widths=[3.4, 2.2, 3.0, 1.6, 2.8, 1.8, 1.8], align_right=(2, 3, 4, 5, 6))
    bullets(doc, [
        f"Có ReLU: (1,0) nhanh nhất ở cả 16 cấu hình, {pct(hi_s)} … {pct(lo_s)} so với (1,1) và {pct(hi_d)} … "
        f"{pct(lo_d)} so với (0,0). Lợi so với (0,0) lớn nhất ở CR 1, nơi tính toán chiếm {share_cr1_cp} thời gian "
        f"(nạp weight {share_cr1_lw}); lợi so với (1,1) lớn nhất ở CR 8, nơi tính toán còn {share_cr8_cp} và nạp weight "
        f"chiếm {share_cr8_lw} (nhiều cluster chia nhau phép tính, còn lượng weight phải nạp không giảm).",
        f"Không ReLU: (1,0) {pct(hi_s0)} … {pct(lo_s0)} so với (1,1); so với (0,0) từ {pct(lo_d0)} đến {pct(hi_d0)}: gần "
        "như ngang, vì gần như không có activation 0 để bỏ qua; ở CR 8 X 4, lượt bắt đầu muộn hơn 2 chu kỳ làm (1,0) chậm "
        "hơn 0,5 %.",
        "Mốc (0,0) có ReLU đo lại hôm 02/12 với RTL hiện tại: giống hệt (0,0) không ReLU ở cả 16 cấu hình, đúng như kỳ vọng "
        "vì chế độ dense không phụ thuộc dữ liệu.",
    ])
    doc.add_heading("6.5. Theo mức số 0", level=2)
    if have_grid:
        g = d["grid"]
        para(doc, "Cùng lưới số 0 như mục 2.4, đo lại tuần này với pe_b ở (1,1) và (1,0) (doc/perf/zero_grid_2026-12-04, "
                  "120 / 120 PASS); (0,0) không phụ thuộc số 0 nên dùng số đo 20/11.")
        doc.add_picture(figs["so_0_ba_che_do"], width=Cm(16.5))
        caption(doc, "Hình 8. Ba chế độ trên lưới số 0: (1,1) ở 0 % và 80 % weight bằng 0, (1,0) ở 0 % và 80 % (hai đường "
                     "của (1,0) trùng nhau: weight 0 không đổi gì), (0,0). Trục tung không bắt đầu từ 0.")
        names = dict(SHAPES)
        beats_at = {w: [names[s_] for s_, _ in SHAPES
                        if tot(g[(s_, w, "0", "sparse")]) < tot(g[(s_, w, "0", "mixed")])] for w in ("0", "0.4", "0.8")}
        same_w = all(tot(g[(s_, w, a, "mixed")]) == tot(g[(s_, "0", a, "mixed")])
                     for s_, _ in SHAPES for w in ("0.4", "0.8") for a in AZ)
        pev_same = all(tot(g[(s_, w, a, "sparse")]) == tot(g[(s_, w, a, "pev")]) for s_, _ in SHAPES
                       for w in ("0", "0.4") for a in ("0", "0.8") if g.get((s_, w, a, "pev")))
        pev_08 = [tot(g[(s_, "0.8", "0", "sparse")]) - tot(g[(s_, "0.8", "0", "pev")]) for s_, _ in SHAPES]
        conv2 = {k: tot(g[k]) for k in [("conv2", "0", "0", "sparse"), ("conv2", "0", "0", "mixed")]}
        bullets(doc, [
            "Activation bằng 0: (1,1) và (1,0) đều bỏ qua, nên hai đường song song nhau; (1,0) thấp hơn (1,1) một khoảng "
            f"gần như không đổi, chính là phần nạp weight bớt đi (Conv 14×14×16→32, 0 % số 0: (1,0) "
            f"{fmt(conv2[('conv2', '0', '0', 'mixed')])} so với (1,1) {fmt(conv2[('conv2', '0', '0', 'sparse')])} chu kỳ).",
            "Weight bằng 0: chỉ (1,1) bỏ qua; (1,0) " + ("cho đúng cùng số chu kỳ ở 0, 40 và 80 % weight bằng 0 (cột "
            "weight luôn ⌈M0/2⌉ word)." if same_w else "thay đổi theo weight bằng 0 (không như mong đợi).") +
            " Không có weight 0 (gần với model thật: 0,3–5 %), (1,0) nhanh hơn (1,1) ở cả 4 layer. Ở 40 % weight bằng 0, "
            f"(1,1) đã nhanh hơn ở {', '.join(beats_at['0.4']) or 'không layer nào'}; ở 80 % thì ở "
            f"{', '.join(beats_at['0.8']) or 'không layer nào'}; layer Dense không bao giờ. Vậy (1,1) chỉ còn đáng dùng "
            "cho model đã prune mạnh; vì thế nó được giữ lại như một chế độ dựng.",
            "pe_b ở (1,1) " + ("cho đúng số chu kỳ của PE.v (lưới 20/11) ở 0 và 40 % weight bằng 0; " if pev_same else
                               "khác PE.v ở 0 hoặc 40 % weight bằng 0; ") +
            "ở 80 % nhanh hơn một chút (" + ", ".join(sgn(v) for v in pev_08) + " chu kỳ ở 4 layer) vì không có chu kỳ "
            "trống sau cột weight 1 word.",
        ])
        rows = []
        for s, sname in SHAPES:
            for a in ("0", "0.4", "0.8"):
                sp, mx, dn = tot(g[(s, "0", a, "sparse")]), tot(g[(s, "0", a, "mixed")]), tot(g[(s, "0", "0", "dense")])
                rows.append([sname if a == "0" else "", f"{int(float(a) * 100)} %", fmt(sp), fmt(dn), fmt(mx),
                             rel(mx, sp), rel(mx, dn)])
        table(doc, ["Layer", "Activation 0", "(1,1)", "(0,0)", "(1,0)", "(1,0) so với (1,1)", "so với (0,0)"], rows,
              widths=[3.6, 2.0, 1.9, 1.9, 1.9, 2.6, 2.4], align_right=(2, 3, 4, 5, 6))
        first_win = {}
        for s_, sname in SHAPES:
            dn = tot(g[(s_, "0", "0", "dense")])
            wins = [a for a in AZ if tot(g[(s_, "0", a, "mixed")]) < dn]
            first_win[sname] = wins[0] if wins else None
        at0 = [f"{sname} {rel(tot(g[(s_, '0', '0', 'mixed')]), tot(g[(s_, '0', '0', 'dense')]))}" for s_, sname in SHAPES
               if tot(g[(s_, "0", "0", "mixed")]) >= tot(g[(s_, "0", "0", "dense")])]
        para(doc, "Weight không có số 0 (gần với model thật). (1,0) nhanh hơn (1,1) ở mọi layer và mọi mức. So với (0,0): "
                  + "; ".join(f"{n} từ {int(float(a) * 100)} % activation bằng 0" if a is not None else f"{n} không lần nào"
                              for n, a in first_win.items())
                  + (". Ở 0 % activation bằng 0, (1,0) chậm hơn (0,0) ở " + ", ".join(at0) + "; toàn bộ phần chênh nằm ở "
                     "pha tính (" + ", ".join(f"{sname} {sgn(ph(g[(s_, '0', '0', 'mixed')], 'compute') - ph(g[(s_, '0', '0', 'dense')], 'compute'))}"
                                             for s_, sname in SHAPES
                                             if tot(g[(s_, "0", "0", "mixed")]) >= tot(g[(s_, "0", "0", "dense")]))
                     + " chu kỳ): mỗi lượt (1,0) có beat đầu muộn hơn (0,0) 2 chu kỳ và vào WAIT sau beat cuối, còn (0,0) "
                     "vào WAIT trước beat cuối 2 chu kỳ (mục 5.4); không có activation 0 thì không có gì bù lại" if at0 else "")
                  + ". Sau ReLU, input của các layer sau layer đầu có 11–87 % số 0 (mục 2.3), nên trong mạng thật (1,0) "
                  "thắng.")
    else:
        para(doc, "(Lưới số 0 tuần này chưa đo xong.)")
    doc.add_heading("6.6. Diện tích và tần số (Vivado)", level=2)
    doc.add_picture(figs["vivado_3_che_do"], width=Cm(15.0))
    caption(doc, "Hình 9. LUT và FF sau place and route của ba chế độ (pe_b).")
    rows = []
    for key, name, _ in VIV:
        v = viv[key]
        rows.append([name, fmt(v["lut"]), fmt(v["ff"]), f"{v['bram']:g} / {v['uram']} / {v['dsp']}",
                     f"+{num(v['wns'], 3)} ns", f"{num(1000.0 / (CLOCK_NS - v['wns']), 1)} MHz",
                     f"{fmt(round(v['pe_lut']))} / {fmt(round(v['pe_ff']))}"])
    table(doc, ["Bản dựng", "LUT", "FF", "BRAM / URAM / DSP", "WNS (4 ns)", "fmax ước", "Mỗi PE: LUT / FF"], rows,
          widths=[4.0, 1.7, 1.7, 2.6, 1.9, 2.0, 2.6], align_right=(1, 2, 4, 5, 6))
    vm, vs, vd = viv["mixed"], viv["sparse"], viv["dense"]
    prod = lambda m, v: tot(relu[m]) * v["lut"]  # noqa: E731
    bullets(doc, [
        f"(1,0) bỏ SPad địa chỉ weight, tầng F và bộ giải mã CSC; làn weight hẹp lại (24 → 16 bit) và hàng bộ đệm weight "
        f"(288 → 192 bit, URAM 12 → 10). Kết quả {rel(vm['lut'], vs['lut'])} LUT, {rel(vm['ff'], vs['ff'])} FF so với "
        f"(1,1); so với (0,0) thêm {fmt(vm['lut'] - vd['lut'])} LUT ({rel(vm['lut'], vd['lut'])}) cho phần bỏ qua "
        "activation 0: bộ ghi và SPad địa chỉ iact, đường activation 12 bit, và 4 RAMB36 ở bộ đệm activation (5 thay vì "
        "4 ở mỗi bộ chuyển đổi activation, vì word activation 24 thay vì 16 bit).",
        f"Cả ba đạt 250 MHz. Phép nhân mới (vị trí × ⌈M0/2⌉) không nằm trong 10 đường găng nhất qua PE.",
        f"Chu kỳ × LUT (MNIST ReLU): (1,0) {rel(prod('mixed', vm), prod('sparse', vs))} so với (1,1), "
        f"{rel(prod('mixed', vm), prod('dense', vd))} so với (0,0). Với hàm không cho số 0, (0,0) nhỏ hơn và chậm hơn "
        "1–2 %, nên tốt hơn một chút theo tích này.",
    ])

    # ---------------------------------------------------------------- 7, 8
    doc.add_heading("7. Việc đã làm trong tuần", level=1)
    table(doc, ["Commit", "Ngày", "Nội dung"], [[c, dt, t] for c, dt, t in COMMITS], widths=[2.0, 1.6, 13.0])
    para(doc, "Tài liệu chi tiết: doc/experiments/2026-11-30_split_sparsity_en.md (kế hoạch), 2026-11-30_pe_b_interface.md, "
              "2026-12-01_s2_*.md (S2.0–S2.6), 2026-12-02_pe_b_default.md (D), 2026-12-02_s3_mixed.md (S3), "
              "2026-12-04_zero_grid_mixed/ (lưới số 0 của báo cáo này); báo cáo Vivado doc/synth/2026-12-0*; số đo "
              "doc/perf/*2026-12-0*.")
    doc.add_heading("8. Bước tiếp theo (cần bạn quyết)", level=1)
    bullets(doc, [
        "Đổi cấu hình mặc định sang (1,0): nhanh nhất ở mọi mạng đã đo, nhỏ hơn (1,1) 22 % LUT. (1,1) vẫn giữ để dùng "
        "khi có model đã prune.",
        "Sửa #48 (chỉ Python): đệm mỗi cột weight dense tới biên word, để số filter lẻ mỗi PE chạy được ở (1,0) và (0,0) "
        "(hiện bị chặn).",
        "S4, tăng tốc trên nền pe_b: lấy trước token đầu lượt (bỏ 2 chu kỳ mỗi lượt của (1,0)); giữ weight trong RAMB18 "
        "và đệm đôi SPad activation (đo 30/11: phần nạp lại weight mỗi lượt chiếm 42–46 % thời gian tính của Conv, đề "
        "xuất −31 … −34 % mỗi layer Conv); 4 phép nhân mỗi PE.",
    ])
    return doc


if __name__ == "__main__":
    document = build()
    document.save(OUT)
    print("wrote", OUT)
