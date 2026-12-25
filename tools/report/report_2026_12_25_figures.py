# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Data and figures of the weekly report of 2026-12-25 (make_progress_report_2026-12-25.py): the N:M0 proposal of
2026-12-17, what was built since, and what was measured. Every number drawn comes from the files below; numbers of the
cycle model are labelled "mô hình" in the figures.

  doc/experiments/2026-12-21_nm0_p1/p15_rtl/<model>_<off|on>_0.json     whole network, dense / longest block (Verilator)
  doc/experiments/2026-12-21_nm0_p1/p15_rtl/<model>_on_0.blocks.txt     weight block of every conv
  doc/experiments/2026-12-23_p2_pa1/rtl/<model>_po1_0_verilator.json    whole network, PASS_OVERLAP = 1
  doc/experiments/2026-12-24_p2_pa2/rtl/<model>_po2_0_verilator.json    whole network, PASS_OVERLAP = 2
  doc/experiments/2026-12-2{3_p2_design,3_p2_pa1,4_p2_pa2}/passes/      every pass of every layer (Icarus probe)
  doc/experiments/2026-12-19_nm0_p0/eval/<model>.json                   accuracy of the integer model, 10,000 images
  doc/experiments/2026-12-19_nm0_p0/variants_log.txt                    accuracy after every epoch (before int8)
  doc/experiments/2026-12-25_weight_columns/facts.json                  filters per column, weight words of every PE
  doc/synth/*/openeye_result.txt, compare_vs_2026-12-07.md              Vivado
"""

import contextlib
import importlib.util
import io
import json
import os
import re
import sys

import matplotlib.pyplot as plt
from matplotlib.patches import Polygon, Rectangle

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EXP = os.path.join(REPO, "doc", "experiments")
P0 = os.path.join(EXP, "2026-12-19_nm0_p0")
P1 = os.path.join(EXP, "2026-12-21_nm0_p1")
DESIGN = os.path.join(EXP, "2026-12-23_p2_design")
PA1 = os.path.join(EXP, "2026-12-23_p2_pa1")
PA2 = os.path.join(EXP, "2026-12-24_p2_pa2")

_spec = importlib.util.spec_from_file_location("nm0_proposal", os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                                            "make_nm0_proposal_2026-12-17.py"))
nm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(nm)            # drawing helpers, number format and the repository's weight encoder
sys.path.insert(0, DESIGN)
with contextlib.redirect_stdout(io.StringIO()):     # prints its tables when imported
    import p2_model  # noqa: E402

fmt, num, signed = nm.fmt, nm.num, nm.signed
canvas, box, arrow, badge, save, new_figure, style_axes = (nm.canvas, nm.box, nm.arrow, nm.badge, nm.save,
                                                           nm.new_figure, nm.style_axes)
SURFACE, INK, INK_2, MUTED, GRID_C, AXIS = nm.SURFACE, nm.INK, nm.INK_2, nm.MUTED, nm.GRID_C, nm.AXIS
S1, S2, S3 = nm.S1, nm.S2, nm.S3                    # weight, activation, MAC: the same meaning as in the proposal
T_BLUE, T_AQUA, T_ORANGE, T_GRAY, T_PE = nm.T_BLUE, nm.T_AQUA, nm.T_ORANGE, nm.T_GRAY, nm.T_PE
PLUM, T_PLUM = "#9b2f6e", "#f3dfe9"                  # psum
PALE = {S1: "#bcd7f6", S2: "#fbcfb8", S3: "#b3e8dc", PLUM: "#e3bfd3"}
PHASE_COLORS = [S1, S2, S3, "#f2a600", "#ee7fac", "#008a17"]       # reference palette, slots 1-6 in fixed order
LEVEL = {"base": "#a9b4c0", "nm50_ft": "#3a86d8", "nm25_sr": "#174a8c"}   # ordinal: less -> more weight zeros
LEVEL_VI = {"base": "Model gốc", "nm50_ft": "Mức 50 %", "nm25_sr": "Mức 25 %"}
MODELS = ("base", "nm50_ft", "nm25_sr")
STAGES = ("off", "on", "pa1", "pa2")
CONVS = [0, 1, 3, 4, 6, 7, 8, 10, 11, 12, 13, 14, 15]


def load(path):
    with open(path) as f:
        return json.load(f)


def data():
    d = {"run": {}, "acc": {}, "zeros": {}, "blocks": {}}
    for m in MODELS:
        d["run"][m, "off"] = load(os.path.join(P1, "p15_rtl", f"{m}_off_0.json"))
        d["run"][m, "on"] = load(os.path.join(P1, "p15_rtl", f"{m}_on_0.json"))
        d["run"][m, "pa1"] = load(os.path.join(PA1, "rtl", f"{m}_po1_0_verilator.json"))
        d["run"][m, "pa2"] = load(os.path.join(PA2, "rtl", f"{m}_po2_0_verilator.json"))
    d["run"]["w80_ft", "on"] = load(os.path.join(P1, "p15_rtl", "w80_ft_on_0.json"))
    d["total"] = {k: v["total_cycles"] for k, v in d["run"].items()}
    for m in MODELS + ("w50_ft", "w70_ft", "w80_ft", "nm50_os", "nm25_os"):
        e = load(os.path.join(P0, "eval", f"{m}.json"))
        d["acc"][m] = e["accuracy"]["hardware_wrapped_psum"]
        d["zeros"][m] = 100 * e["weight_zero_fraction"]
    for m in MODELS + ("w80_ft",):
        text = open(os.path.join(P1, "p15_rtl", f"{m}_on_0.blocks.txt")).read()
        d["blocks"][m] = {int(a): int(b) for a, b in re.findall(r"layer (\d+): weight block (\d+) of", text)}
    where = {"on": DESIGN, "pa1": PA1, "pa2": PA2}
    d["pass"], d["mac_share"] = {}, {}
    for m in ("nm50_ft", "nm25_sr"):
        for s, w in where.items():
            mac = span = 0
            for layer in p2_model.LAYERS:
                ps, _ = p2_model.passes(os.path.join(w, "passes", f"{m}_L{layer}.json"))
                d["pass"][m, s, layer] = (ps[-1]["c"] - ps[0]["c"]) / (len(ps) - 1)
                mac += sum(p["mac"] for p in ps[:-1])
                span += ps[-1]["c"] - ps[0]["c"]
            d["mac_share"][m, s] = 100 * mac / span
    d["model"] = p2_options()
    # cycles from the first to the last weight word a pass multiplies (the slowest PE), mean over the passes
    d["mac_pass"] = {(m, n): (lambda ps: sum(q["mac_end"] - 6 for q in ps) / len(ps))(
        p2_model.passes(os.path.join(PA2, "passes", f"{m}_L{n}.json"))[0]) for m in ("nm50_ft", "nm25_sr") for n in (3, 11)}
    d["facts"] = load(os.path.join(EXP, "2026-12-25_weight_columns", "facts.json"))
    log = open(os.path.join(P0, "variants_log.txt")).read()
    d["epochs"] = {m: [float(x) for x in re.findall(r"epoch \d+, loss [\d.]+, test accuracy ([\d.]+) %",
                                                    re.search(rf"== {m}: .*?(?=\n== |\Z)", log, re.S).group(0))]
                   for m in ("nm50_ft", "nm25_sr")}
    d["kept"] = {r["density"]: 100 * r["block16"] for r in
                 load(os.path.join(EXP, "2026-12-17_nm0_proposal", "analysis.json"))["l1_kept"]}
    return d


def p2_options():
    """Whole-network cycles of the options in the design's table (p2_model.txt / .json), read back from the document."""
    text = open(os.path.join(EXP, "2026-12-23_p2_design.md")).read()
    out = {}
    for key, label in (("pa1", r"A = PA1"), ("pa2", r"A \+ B \+ E = \*\*PA2\*\*"), ("pa3", r"PA2 \+ F = PA3"),
                       ("p4", r"\*PA2 \+ P4 \(gửi iact nhanh gấp đôi\)\*")):
        row = re.search(r"^\| " + label + r" \|(.*)\|(.*)\|$", text[text.index("Cả mạng VGG16-narrow (ảnh 0"):], re.M)
        out[key] = {m: int(re.search(r"\d{3}\.\d{3}", c).group().replace(".", ""))
                    for m, c in zip(("nm50_ft", "nm25_sr"), row.groups())}
    return out


def change(new, old, digits=1):
    return signed(100 * (new - old) / old, digits)


# ====================================================================================== 1. summary
def fig_stages(path, d):
    """Whole-network cycles after each stage, one panel per model."""
    names = ["Mạch và toolchain cũ", "Khối weight ngắn\n(P1, chỉ Python)", "Gửi activation chồng\n(P2 chặng 1)",
             "Gửi cả weight chồng,\nbắt đầu sớm (P2 chặng 2)"]
    fig, axes = new_figure(7.6, 2.55, 1, 3, sharex=True, sharey=True)
    base0 = d["total"]["base", "off"]
    for ax, m in zip(axes, MODELS):
        style_axes(ax, "x")
        for k, s in enumerate(STAGES):
            v = d["total"][m, s]
            ax.barh(3 - k, v / 1000, height=0.62, color=LEVEL[m], edgecolor="none")
            text = f"{fmt(v)}" + ("" if abs(v - base0) < 100 else f"  ({change(v, base0)})")
            inside = v > 0.72 * base0
            ax.text(v / 1000 + (-12 if inside else 12), 3 - k, text, va="center", ha="right" if inside else "left",
                    fontsize=5.9, color="#ffffff" if inside and m != "base" else INK,
                    fontweight="bold" if k == 3 else "normal")
        ax.set_yticks(range(4), names[::-1], fontsize=6.3, color=INK)
        ax.set_xlim(0, 1090)
        ax.set_xticks([0, 250, 500, 750])
        zero = {"base": "không ép weight về 0", "nm50_ft": f"{num(d['zeros'][m])} % weight bằng 0",
                "nm25_sr": f"{num(d['zeros'][m])} % weight bằng 0"}[m]
        ax.set_title(f"{LEVEL_VI[m]}\n{zero}, đúng {num(d['acc'][m], 2)} %", fontsize=6.9, color=INK, pad=5,
                     linespacing=1.35)
    axes[1].set_xlabel("nghìn chu kỳ cho một ảnh (đo trên RTL); trong ngoặc: so với model gốc trên mạch cũ", fontsize=6.4,
                       color=INK_2)
    fig.subplots_adjust(wspace=0.09)
    save(fig, path)


# ====================================================================================== 2. status and timeline
DONE, OPEN_, DROP = "#d7f3ec", "#ffffff", "#ececec"


def status_box(ax, n, x, y, w, h, text, state, chip):
    fc = {"done": DONE, "part": DONE, "open": OPEN_, "drop": DROP}[state]
    box(ax, x, y, w, h, "", fc, ls="--" if state == "open" else "-", ec=INK_2)
    ax.text(x + w / 2, y + h / 2 + 0.2, text, ha="center", va="center", fontsize=6.1, color=INK, linespacing=1.3)
    ax.text(x + w / 2, y + 0.22, chip, ha="center", va="center", fontsize=5.9, color=INK, fontweight="bold")
    badge(ax, x + 0.05, y + h - 0.05, n, size=6.0)


def fig_status(path):
    fig, ax = canvas(7.6, 5.75, 16.6, 12.6)
    lanes = [("Huấn luyện\n(PyTorch)", 8.75, 12.5, T_AQUA), ("Toolchain\n(Python)", 4.65, 8.4, T_BLUE),
             ("Phần cứng\n(RTL)", 0.55, 4.3, T_ORANGE)]
    for name, y0, y1, fc in lanes:
        ax.add_patch(Rectangle((0.1, y0), 16.4, y1 - y0, fc="#fafafa", ec=AXIS, lw=0.6))
        ax.add_patch(Rectangle((0.1, y0), 1.0, y1 - y0, fc=fc, ec=AXIS, lw=0.6))
        ax.text(0.6, (y0 + y1) / 2, name, rotation=90, ha="center", va="center", fontsize=6.8, color=INK,
                fontweight="bold", linespacing=1.2)
    xs, W_, H_ = [1.5, 5.3, 9.1, 12.9], 3.3, 2.25
    ya, yb, yc = 9.55, 5.4, 1.35
    steps = [
        (1, xs[0], ya, "Model gốc đã\nhuấn luyện", "done", "✓ xong"),
        (2, xs[1], ya, "Tìm các filter nằm\nchung một cột của PE", "done", "✓ xong"),
        (3, xs[2], ya, "Mỗi cột chỉ giữ 8 (hoặc 4)\ntrong 16 weight", "done", "✓ xong"),
        (4, xs[3], ya, "Cho model học tiếp\nđể lấy lại độ chính xác", "done", "✓ 90,43 % / 89,76 %"),
        (5, xs[3], yb, "Đổi nhãn filter khi chạy\ntrên bản dựng khác", "open", "chưa làm, chưa cần"),
        (6, xs[2], yb, "Xuất model,\nđổi sang số nguyên 8 bit", "done", "✓ xong"),
        (7, xs[1], yb, "Khối weight dài bằng\nkhối mã hoá dài nhất", "done", "✓ xong (mặc định)"),
        (8, xs[0], yb, "Khối của mỗi PE\n96 → 48 / 24 word", "done", "✓ đo đúng 48 / 24"),
        (9, xs[0], yc, "Nạp weight qua DMA\nít word hơn", "done", "✓ −49 % / −73 %"),
        (10, xs[1], yc, "Gửi weight mỗi lượt\nngắn hơn", "done", "✓ 98 → 50 / 26 chu kỳ"),
        (11, xs[2], yc, "Mỗi lượt ngắn hơn,\ncả mạng nhanh hơn", "done", "✓ −31 % / −42 %"),
        (12, xs[3], yc, "Sửa RTL: hai ngăn nhớ,\ngiữ weight trong PE", "part", "✓ hai ngăn (phần kia bỏ)")]
    for s in steps:
        status_box(ax, s[0], s[1], s[2], W_, H_, *s[3:])
    for i in range(3):
        arrow(ax, xs[i] + W_, ya + H_ / 2, xs[i + 1], ya + H_ / 2)
        arrow(ax, xs[3 - i], yb + H_ / 2, xs[2 - i] + W_, yb + H_ / 2)
        arrow(ax, xs[i] + W_, yc + H_ / 2, xs[i + 1], yc + H_ / 2)
    arrow(ax, xs[3] + W_ / 2, ya - 0.02, xs[3] + W_ / 2, yb + H_ + 0.02)
    arrow(ax, xs[0] + W_ / 2, yb - 0.02, xs[0] + W_ / 2, yc + H_ + 0.02)
    gx, gy = xs[0] + W_ / 2, (yb + yc + H_) / 2
    ax.add_patch(Polygon([[gx - 0.36, gy], [gx, gy + 0.36], [gx + 0.36, gy], [gx, gy - 0.36]], closed=True, fc=DONE,
                         ec=INK_2, lw=0.8, zorder=4))
    ax.text(gx, gy, "✓", ha="center", va="center", fontsize=7, color=INK, zorder=5, fontweight="bold")
    ax.text(gx + 0.55, gy, "cổng kiểm: RTL đúng từng bit khi khối ngắn hơn (đạt 22/12)", fontsize=6.1, color=INK, va="center")
    for k, (fc, ls, text) in enumerate(((DONE, "-", "đã làm và đã đo"), (OPEN_, "--", "chưa làm"))):
        ax.add_patch(Rectangle((1.5 + k * 3.6, 0.02), 0.45, 0.3, fc=fc, ec=INK_2, lw=0.8, ls=ls))
        ax.text(2.05 + k * 3.6, 0.17, text, fontsize=6.0, color=INK, va="center")
    ax.text(16.45, 0.17, "hai số cách nhau bởi dấu / là mức 50 % / mức 25 %", fontsize=5.8, color=INK_2, ha="right", va="center")
    save(fig, path)


def fig_timeline(path):
    fig, ax = canvas(7.6, 2.75, 16.6, 6.0)
    x0, dx = 4.7, 1.3
    days = list(range(17, 26))
    for k, day in enumerate(days):
        ax.add_patch(Rectangle((x0 + k * dx, 0.35), dx, 4.95, fc="#fafafa" if k % 2 else SURFACE, ec="none"))
        ax.text(x0 + (k + 0.5) * dx, 5.55, f"{day}/12", ha="center", va="center", fontsize=6.4, color=INK_2)

    def at(day, hour):
        return x0 + (day - 17 + hour / 24) * dx
    rows = [("Đề xuất và kế hoạch", [(17, 9, 19, 11, S1)], "tài liệu"),
            ("P0: quy tắc, học tiếp, độ chính xác", [(19, 11.1, 21, 17, S1)], "không sửa RTL"),
            ("P1: khối weight ngắn", [(21, 17.1, 23, 11.1, S1)], "không sửa RTL"),
            ("P2: thiết kế, duyệt, chặng 1", [(23, 11.2, 23, 21.8, S2)], "sửa RTL"),
            ("P2: chặng 2", [(24, 0, 24, 21.1, S2)], "sửa RTL"),
            ("Báo cáo này", [(25, 0, 25, 12, MUTED)], "")]
    for k, (name, bars, kind) in enumerate(rows):
        y = 4.55 - k * 0.8
        ax.text(0.1, y + 0.22, name, fontsize=6.5, color=INK, va="center")
        for a, ha, b, hb, c in bars:
            ax.add_patch(Rectangle((at(a, ha), y), at(b, hb) - at(a, ha), 0.44, fc=c, ec="none"))
            ax.text(at(b, hb) + 0.12, y + 0.22, kind, fontsize=5.9, color=INK_2, va="center")
    save(fig, path)


# ====================================================================================== 3. background
def fig_system(path):
    fig, ax = canvas(7.6, 3.75, 16.6, 8.1)
    box(ax, 0.1, 3.1, 1.9, 1.9, "Bộ nhớ\nngoài\n(DDR)", T_GRAY, size=6.6)
    box(ax, 2.7, 3.1, 1.1, 1.9, "DMA\n64 bit", T_GRAY, size=6.6)
    arrow(ax, 2.0, 4.05, 2.7, 4.05)
    ax.add_patch(Rectangle((4.3, 0.45), 12.2, 7.1, fc="#fcfcfc", ec=INK_2, lw=0.9))
    ax.text(4.45, 7.3, "OpenEye trên FPGA", fontsize=6.8, color=INK, fontweight="bold", va="center")
    for y, text, fc in ((5.35, "Bộ đệm\nweight", T_BLUE), (3.3, "Bộ đệm\nactivation", T_ORANGE), (1.25, "Bộ đệm\npsum", T_PLUM)):
        box(ax, 4.75, y, 1.7, 1.4, text, fc, size=6.4)
    arrow(ax, 3.8, 4.3, 4.72, 5.9)
    arrow(ax, 3.8, 4.0, 4.72, 4.0)
    ax.text(8.55, 6.95, "48 PE (4 cụm × 12)", fontsize=6.4, color=INK, ha="center", va="center")
    for cx in range(2):
        for cy in range(2):
            gx, gy = 7.2 + cx * 1.45, 1.35 + cy * 2.8
            ax.add_patch(Rectangle((gx, gy), 1.25, 2.45, fc=SURFACE, ec=INK_2, lw=0.7))
            for i in range(4):
                for j in range(3):
                    ax.add_patch(Rectangle((gx + 0.08 + i * 0.28, gy + 0.13 + j * 0.76), 0.23, 0.66, fc=T_AQUA, ec=INK_2, lw=0.5))
    for y, c in ((6.05, S1), (4.0, S2)):
        arrow(ax, 6.45, y, 7.17, y, color=c)
    arrow(ax, 7.17, 1.95, 6.47, 1.95, color=PLUM)
    ax.plot([9.69, 11.0], [4.93, 7.0], color=MUTED, lw=0.7, ls="--")
    ax.plot([9.69, 11.0], [4.43, 0.9], color=MUTED, lw=0.7, ls="--")
    ax.add_patch(Rectangle((11.0, 0.9), 5.3, 6.1, fc=T_PE, ec=INK_2, lw=0.9))
    ax.text(13.65, 6.7, "Bên trong một PE", fontsize=6.8, color=INK, fontweight="bold", ha="center", va="center")
    box(ax, 11.25, 4.75, 2.25, 1.5, "SPad weight\n12 cột × 16 weight\n= 96 word", T_BLUE, size=5.9)
    box(ax, 11.25, 2.75, 2.25, 1.5, "SPad activation\n12 giá trị", T_ORANGE, size=5.9)
    box(ax, 14.0, 3.5, 2.05, 1.95, "Nhân-cộng\n(MAC)\n1 word =\n2 weight\nmỗi chu kỳ", T_AQUA, size=5.9)
    box(ax, 12.6, 1.15, 2.25, 1.15, "psum\n(16 tổng tạm)", T_PLUM, size=5.9)
    arrow(ax, 13.5, 5.3, 13.98, 4.9)
    arrow(ax, 13.5, 3.6, 13.98, 4.0)
    arrow(ax, 14.9, 3.48, 14.3, 2.32)
    for x, y, n in ((6.8, 6.35, 1), (6.8, 4.3, 2), (16.05, 5.4, 3), (6.8, 2.25, 4)):
        badge(ax, x, y, n)
    ax.text(0.1, 0.05, "Một lượt:  ① gửi weight   ② gửi activation   ③ các PE nhân-cộng   ④ trả tổng tạm (psum) về bộ đệm.  "
            "SPad = bộ nhớ nhỏ trong PE.", fontsize=6.2, color=INK, va="bottom")
    save(fig, path)


# ====================================================================================== 4. the steps
def fig_groups(path):
    fig, ax = canvas(7.6, 2.55, 16.6, 5.6)
    ramp = ["#cfe2f8", "#8fbdf0", "#3a86d8", "#174a8c"]
    x0, w = 3.2, 0.205

    def strip(y, k_, title, sub):
        ax.text(0.1, y + 0.42, title, fontsize=6.6, color=INK, va="center", fontweight="bold")
        ax.text(0.1, y + 0.02, sub, fontsize=5.9, color=INK_2, va="center")
        for f in range(64):
            g = f // 16 if k_ == 1 else f % 4
            ax.add_patch(Rectangle((x0 + f * w, y - 0.1), w, 0.72, fc=ramp[g], ec=SURFACE, lw=0.4))
        for f in (0, 16, 32, 48, 63):
            ax.text(x0 + (f + 0.5) * w, y - 0.32, str(f), fontsize=5.1, color=INK_2, ha="center", va="center")
    ax.text(x0, 5.35, "64 filter của một layer, đánh số từ 0 đến 63; cùng màu = nằm chung một cột trong PE", fontsize=6.3,
            color=INK, va="center")
    strip(4.2, 1, "Layer ảnh lớn", "(32 × 32, 16 × 16)")
    strip(2.75, 4, "Layer ảnh nhỏ", "(4 × 4, 2 × 2)")
    for g, text in enumerate(("nhóm 0", "nhóm 1", "nhóm 2", "nhóm 3")):
        ax.add_patch(Rectangle((x0 + g * 2.4, 1.55), 0.42, 0.34, fc=ramp[g], ec="none"))
        ax.text(x0 + g * 2.4 + 0.54, 1.72, text, fontsize=6.0, color=INK, va="center")
    ax.text(0.1, 0.72, "Ảnh lớn: 16 filter liền nhau vào một cột.  Ảnh nhỏ: phần cứng tính 4 filter cùng lúc trên 4 vùng PE, nên một "
            "cột gồm\ncác filter cách nhau 4.  Đặt số 0 theo nhầm nhóm thì phần cứng không được lợi.", fontsize=6.2, color=INK,
            va="center", linespacing=1.45)
    save(fig, path)


EXAMPLE = [12, -3, 45, 7, -28, 2, 19, -51, 5, -9, 33, 1, -16, 24, -6, 4]     # one column, int8 (illustrative)


def keep(column, words):
    order = sorted(range(15), key=lambda j: -abs(column[j]))[:2 * words - 1]
    return [v if (j in order or j == 15) else 0 for j, v in enumerate(column)]


def fig_rule(path):
    fig, ax = canvas(7.6, 3.55, 16.6, 7.7)
    x0, cw, ch = 2.5, 0.8, 0.62
    rows = [("Cột gốc", EXAMPLE, 6.35), ("Mức 50 %\ngiữ 8", keep(EXAMPLE, 4), 4.2), ("Mức 25 %\ngiữ 4", keep(EXAMPLE, 2), 1.75)]
    for j in range(16):
        ax.text(x0 + (j + 0.5) * cw, 7.25, f"f{j}", fontsize=5.6, color=INK_2, ha="center", va="center")
    for name, col, y in rows:
        ax.text(0.1, y + ch / 2, name, fontsize=6.6, color=INK, va="center", linespacing=1.25, fontweight="bold")
        for j, v in enumerate(col):
            ax.add_patch(Rectangle((x0 + j * cw, y), cw, ch, fc=T_BLUE if v else SURFACE, ec=INK_2 if j < 15 else INK,
                                   lw=0.5 if j < 15 else 1.6, zorder=3 if j == 15 else 2))
            ax.text(x0 + (j + 0.5) * cw, y + ch / 2, str(v).replace("-", "−"), fontsize=6.0, color=INK if v else MUTED,
                    ha="center", va="center", zorder=4)
        entries = nm.cwe.column_entries(list(col))
        words = [entries[k:k + 2] for k in range(0, len(entries), 2)]
        ax.text(x0 - 0.12, y - 0.55, "thành word:", fontsize=5.7, color=INK_2, ha="right", va="center")
        for k, pair in enumerate(words):
            box(ax, x0 + k * 1.6, y - 0.82, 1.5, 0.52, " | ".join(str(e[0]).replace("-", "−") for e in pair), "#ffffff",
                size=5.7, lw=0.7)
        box(ax, x0 + 8 * 1.6 + 0.1, y - 0.82, 1.15, 0.52, f"{len(words)} word", T_AQUA, size=6.0, bold=True)
    ax.text(0.1, 0.35, "f0 … f15: 16 filter chung cột. Viền đậm: vị trí cuối, luôn được giữ. Mỗi word chứa 2 weight khác 0 (kèm số 0 "
            "đứng trước nó, không vẽ).", fontsize=6.1, color=INK, va="center")
    save(fig, path)


def fig_capacity(path):
    """The weight memory of one PE as 12 columns x 16 rows, and where the 16 comes from."""
    fig, ax = canvas(7.6, 3.3, 16.6, 7.2)
    x0, y0, cw, ch = 1.55, 0.75, 0.56, 0.3
    ax.text(x0 + 6 * cw, 6.95, "Bộ nhớ weight của một PE (một ô = 1 weight)", fontsize=6.6, color=INK, ha="center", va="center",
            fontweight="bold")
    for c in range(12):
        for r in range(16):
            ax.add_patch(Rectangle((x0 + c * cw + 0.03, y0 + r * ch + 0.02), cw - 0.06, ch - 0.04,
                                   fc=S1 if c == 0 else T_BLUE, ec="none"))
        ax.text(x0 + (c + 0.5) * cw, y0 + 16 * ch + 0.18, f"a{c}", fontsize=5.4, color=INK_2, ha="center", va="center")
    for k in range(4):
        a, b = x0 + 3 * k * cw + 0.05, x0 + 3 * (k + 1) * cw - 0.05
        ax.plot([a, a, b, b], [6.08, 6.18, 6.18, 6.08], color=INK_2, lw=0.7)
        ax.text((a + b) / 2, 6.42, f"kênh {k + 1}", fontsize=5.7, color=INK, ha="center", va="center")
    for r in (0, 15):
        ax.text(x0 - 0.12, y0 + (15 - r + 0.5) * ch, f"filter {r + 1}", fontsize=5.5, color=INK_2, ha="right", va="center")
    ax.text(x0 - 0.75, y0 + 8 * ch, "16\nweight", fontsize=6.2, color=INK, ha="center", va="center", fontweight="bold")
    ax.text(x0 + 6 * cw, 0.42, "12 cột: mỗi cột ứng với một activation (a0 … a11)", fontsize=6.0, color=INK, ha="center",
            va="center")
    bx, bw = 9.35, 7.1
    rows = [("Sức chứa của bộ nhớ", "96 word × 2 weight = 192 weight", T_BLUE, 5.3),
            ("Số cột trong một lượt", "3 (chiều rộng kernel) × 4 (kênh vào) = 12 cột", T_ORANGE, 3.55),
            ("Số weight mỗi cột", "192 / 12 = 16 weight = 16 filter", T_AQUA, 1.8)]
    for k, (head, text, color, y) in enumerate(rows):
        ax.add_patch(Rectangle((bx, y), bw, 1.2, fc=color, ec=INK_2, lw=0.8))
        ax.text(bx + bw / 2, y + 0.84, head, fontsize=6.0, color=INK_2, ha="center", va="center")
        ax.text(bx + bw / 2, y + 0.38, text, fontsize=6.7, color=INK, ha="center", va="center", fontweight="bold")
        if k < 2:
            arrow(ax, bx + bw / 2, y - 0.04, bx + bw / 2, y - 0.5)
    ax.text(bx, 1.05, "Cột xanh đậm: 16 weight cùng nhân với activation a0,\nmỗi weight thuộc một filter.", fontsize=5.9, color=INK,
            va="center", linespacing=1.4)
    save(fig, path)


def fig_word(path):
    """The 24-bit word of the PE and its packing into the 64-bit words of the DMA."""
    fig, ax = canvas(7.6, 2.75, 16.6, 6.0)
    ax.text(0.1, 5.72, "Một word trong PE: 24 bit", fontsize=6.7, color=INK, fontweight="bold", va="center")
    x, u = 0.1, 0.4
    for bits, text, color in ((4, "đếm 0\n4 bit", T_GRAY), (8, "weight thứ nhất\n8 bit", T_BLUE), (4, "đếm 0\n4 bit", T_GRAY),
                              (8, "weight thứ hai\n8 bit", T_BLUE)):
        ax.add_patch(Rectangle((x, 4.2), bits * u, 1.05, fc=color, ec=INK_2, lw=0.8))
        ax.text(x + bits * u / 2, 4.72, text, fontsize=5.7, color=INK, ha="center", va="center", linespacing=1.3)
        x += bits * u
    for k, y in enumerate((5.1, 4.02)):
        box(ax, 11.6, y - 0.1, 2.0, 0.72, f"bộ nhân {k + 1}", T_AQUA, size=6.0)
        arrow(ax, x + 0.08, 4.72, 11.52, y + 0.26)
    ax.text(13.8, 4.88, "PE có 2 bộ nhân,\nmỗi chu kỳ dùng\n1 word = 2 weight", fontsize=5.9, color=INK, va="center",
            linespacing=1.35)
    ax.text(0.1, 3.35, "Đường DMA: 64 bit mỗi nhịp, các word 24 bit (số 1 đến 12) nằm nối tiếp nhau", fontsize=6.7, color=INK, fontweight="bold",
            va="center")
    v = 16.3 / 320
    ramp = (T_BLUE, "#b7d3f5")
    for k in range(12):
        ax.add_patch(Rectangle((0.1 + 24 * k * v, 1.55), 24 * v, 0.75, fc=ramp[k % 2], ec="none"))
        ax.text(0.1 + 24 * (k + 0.5) * v, 1.92, str(k + 1), fontsize=6.0, color=INK, ha="center", va="center")
    ax.add_patch(Rectangle((0.1 + 288 * v, 1.55), 32 * v, 0.75, fc=T_GRAY, ec="none"))
    ax.text(0.1 + 304 * v, 1.92, "trống", fontsize=5.4, color=INK_2, ha="center", va="center")
    for k in range(5):
        ax.add_patch(Rectangle((0.1 + 64 * k * v, 1.42), 64 * v, 1.01, fc="none", ec=INK, lw=1.1, zorder=4))
        ax.text(0.1 + 64 * (k + 0.5) * v, 2.72, f"nhịp {k + 1}: 64 bit", fontsize=5.7, color=INK_2, ha="center", va="center")
    ax.text(0.1, 0.8, "12 word × 24 bit = 288 bit, đi trong 5 nhịp (320 bit). Một nhịp DMA vì vậy chở nhiều hơn 2 weight; giới hạn 2 "
            "weight là của word trong PE.", fontsize=6.0, color=INK, va="center")
    save(fig, path)


def fig_algorithm(path):
    """The proposal's algorithm as six blocks, with the loop of the 25 % level."""
    fig, ax = canvas(7.6, 3.3, 16.6, 7.25)

    def block(x, y, n, title, body, fc):
        ax.add_patch(Rectangle((x, y), 5.0, 2.35, fc=fc, ec=INK_2, lw=0.8))
        badge(ax, x + 0.38, y + 1.93, n)
        ax.text(x + 0.72, y + 1.93, title, fontsize=6.6, color=INK, va="center", fontweight="bold")
        ax.text(x + 0.2, y + 0.83, body, fontsize=6.0, color=INK, va="center", linespacing=1.45)
    block(0.1, 4.1, 1, "Tìm cột", "Filter nào chung một cột của PE:\nf = p · 16 · K + j · K + o\n(j = 0 … 15 là vị trí trong cột)", T_BLUE)
    block(5.8, 4.1, 2, "Chọn weight giữ lại", "Mỗi cột giữ vị trí cuối, và\n7 (hoặc 3) weight lớn nhất còn lại.\nCác vị trí khác đặt về 0", T_BLUE)
    block(11.5, 4.1, 3, "Học tiếp", "Weight được giữ học thêm để bù\nphần đã mất: 3 vòng (mức 50 %),\n12 vòng (mức 25 %)", T_BLUE)
    block(0.1, 0.35, 4, "Đổi số nguyên và nén", "Weight thành số 8 bit.\nMỗi cột chỉ còn các ô khác 0,\n2 ô vào một word", T_AQUA)
    block(5.8, 0.35, 5, "Đặt độ dài khối", "Đếm word của từng PE.\nĐộ dài khối của layer =\nkhối dài nhất: 48 hoặc 24 word", T_AQUA)
    block(11.5, 0.35, 6, "Gửi chồng lượt", "Phần cứng gửi dữ liệu lượt k+1\ntrong lúc PE đang tính lượt k", T_ORANGE)
    for y in (5.2, 1.45):
        arrow(ax, 5.12, y, 5.76, y)
        arrow(ax, 10.82, y, 11.46, y)
    ax.plot([14.0, 14.0, 2.6], [4.08, 3.35, 3.35], color=INK_2, lw=0.9)
    arrow(ax, 2.6, 3.35, 2.6, 2.74)
    ax.plot([14.0, 14.0, 8.3], [6.47, 6.78, 6.78], color=INK_2, lw=0.9, ls="--")
    arrow(ax, 8.3, 6.78, 8.3, 6.49)
    ax.text(11.15, 7.03, "mức 25 %: chọn lại sau mỗi bước học (10 vòng đầu)", fontsize=5.9, color=INK_2, ha="center", va="center")
    ax.text(0.1, 0.08, "Xanh dương: lúc huấn luyện.  Lục: toolchain, lúc xuất model.  Cam: phần cứng.", fontsize=6.0, color=INK_2, va="center")
    save(fig, path)


ZONES = ["#cfe2f8", "#8fbdf0", "#3a86d8", "#174a8c"]                          # the colours of fig_groups


def fig_zones(path):
    """The PE array as 3 rows x 16 columns, and how many filter groups fit side by side for an output width."""
    fig, ax = canvas(7.6, 3.1, 16.6, 6.8)
    x0, w, h = 4.1, 0.58, 0.34
    rows = [(4.95, 1, "Ảnh rộng 16 hoặc 32", "một hàng ảnh chiếm cả 16 cột PE", ["1 nhóm: filter 0, 1, 2, …, 15"]),
            (2.85, 2, "Ảnh rộng 8", "chiếm 8 cột, còn chỗ nhóm nữa", ["filter 0, 2, 4, …, 30", "filter 1, 3, 5, …, 31"]),
            (0.75, 4, "Ảnh rộng 4 hoặc 2", "chiếm 4 cột, đủ chỗ 4 nhóm",
             ["0, 4, 8, …, 60", "1, 5, 9, …, 61", "2, 6, 10, …, 62", "3, 7, 11, …, 63"])]
    ax.text(x0 + 8 * w, 6.55, "48 PE = 3 hàng (3 hàng của kernel) × 16 cột (vị trí ngang của ảnh ra)", fontsize=6.4, color=INK,
            ha="center", va="center", fontweight="bold")
    for y, k_, title, note, labels in rows:
        ax.text(0.1, y + 0.72, title, fontsize=6.6, color=INK, va="center", fontweight="bold")
        ax.text(0.1, y + 0.3, note, fontsize=5.6, color=INK_2, va="center")
        for c in range(16):
            for r in range(3):
                ax.add_patch(Rectangle((x0 + c * w + 0.03, y + r * h + 0.02), w - 0.06, h - 0.04, fc=ZONES[c // (16 // k_)], ec=INK_2, lw=0.3))
        span = 16 // k_
        for z in range(k_):
            a, b = x0 + z * span * w + 0.05, x0 + (z + 1) * span * w - 0.05
            ax.plot([a, a, b, b], [y - 0.06, y - 0.15, y - 0.15, y - 0.06], color=INK_2, lw=0.7)
            ax.text((a + b) / 2, y - 0.4, labels[z], fontsize=5.8, color=INK, ha="center", va="center")
        ax.text(x0 + 16 * w + 0.25, y + 0.5, f"K = {k_}\n{k_} nhóm cùng lúc", fontsize=6.2, color=INK, va="center", linespacing=1.4)
    save(fig, path)


def fig_column_end(path):
    """Why the last position is kept: the entries of a column cover positions, and the count must reach 16."""
    fig, ax = canvas(7.6, 3.35, 16.6, 7.35)
    x0, w = 3.35, 0.62
    keep7 = {2, 4, 6, 7, 10, 12, 13}
    cases = [(5.0, "Giữ vị trí cuối", "7 lớn nhất + vị trí cuối", keep7 | {15}),
             (2.85, "Bỏ vị trí cuối", "7 weight lớn nhất", keep7),
             (0.7, "Bỏ vị trí cuối", "8 weight lớn nhất", keep7 | {0})]
    for f in range(16):
        ax.text(x0 + (f + 0.5) * w, 6.62, str(f + 1), fontsize=5.6, color=INK_2, ha="center", va="center")
    ax.text(x0 - 0.15, 6.62, "vị trí trong cột", fontsize=5.8, color=INK_2, ha="right", va="center")
    ax.text(x0 + 16 * w + 0.2, 6.62, "đếm tới 16", fontsize=5.8, color=INK_2, va="center")
    for y, title, note, kept_ in cases:
        column = [v if i in kept_ else 0 for i, v in enumerate(EXAMPLE)]
        entries = nm.cwe.column_entries(column)
        words = nm.cwe.encoded_words([column], 2)
        assert sum(gap + 1 for _, gap in entries) == 16
        ax.text(0.1, y + 0.72, title, fontsize=6.6, color=INK, va="center", fontweight="bold")
        ax.text(0.1, y + 0.28, note, fontsize=5.8, color=INK_2, va="center")
        pos = 0
        for value, gap in entries:
            end = value == 0
            ax.add_patch(Rectangle((x0 + pos * w + 0.03, y), (gap + 1) * w - 0.06, 0.95, fc=T_ORANGE if end else T_BLUE,
                                   ec=S2 if end else INK_2, lw=1.4 if end else 0.7))
            ax.text(x0 + (pos + (gap + 1) / 2) * w, y + 0.62, num(value, 0), fontsize=6.2 if gap else 5.4, color=INK, ha="center",
                    va="center", fontweight="bold")
            ax.text(x0 + (pos + (gap + 1) / 2) * w, y + 0.24, f"+{gap + 1}", fontsize=5.5, color=INK_2, ha="center", va="center")
            pos += gap + 1
            ax.text(x0 + pos * w - 0.03, y - 0.2, str(pos), fontsize=5.3, color=INK_2, ha="right", va="center")
        real = sum(v != 0 for v, _ in entries)
        ax.text(x0 + 16 * w + 0.2, y + 0.5, f"{len(entries)} ô = {words} word\n{real} weight thật", fontsize=6.2, color=INK, va="center",
                fontweight="bold", linespacing=1.4)
    ax.text(0.1, 0.1, "Mỗi khung là một ô: giá trị, và số vị trí ô đó phủ (số 0 đứng trước + chính nó).  Số nhỏ bên dưới: PE đã đếm tới đâu.  "
            "Cam: ô kết thúc, giá trị 0.", fontsize=5.8, color=INK_2, va="center")
    save(fig, path)


def fig_transfers(path):
    """The three movements of data: DMA to the buffers, buffers to the PEs, PE memory to the multipliers."""
    fig, ax = canvas(7.6, 3.0, 16.6, 6.6)
    box(ax, 0.1, 2.55, 1.75, 1.5, "Máy tính:\ntoolchain\ntạo dữ liệu", SURFACE, size=6.0, ls="--")
    box(ax, 2.75, 2.55, 1.6, 1.5, "Bộ nhớ\nngoài\n(DDR)", T_GRAY, size=6.2)
    ax.add_patch(Rectangle((6.1, 1.6), 10.4, 3.6, fc="#fcfcfc", ec=INK_2, lw=0.9))
    ax.text(6.25, 4.92, "Trên chip FPGA", fontsize=6.4, color=INK, fontweight="bold", va="center")
    box(ax, 6.35, 2.55, 1.95, 1.5, "Bộ đệm chung\nweight,\nactivation", T_BLUE, size=6.0)
    ax.add_patch(Rectangle((10.3, 1.85), 6.0, 2.85, fc=T_PE, ec=INK_2, lw=0.8))
    ax.text(10.45, 4.42, "Trong mỗi PE (48 PE)", fontsize=6.1, color=INK, fontweight="bold", va="center")
    box(ax, 10.5, 3.12, 2.2, 0.85, "ngăn B (lượt k+1)", SURFACE, size=5.7, ls="--")
    box(ax, 10.5, 2.05, 2.2, 0.85, "ngăn A (lượt k)", "#fbcfb8", size=5.7)
    box(ax, 14.4, 2.05, 1.7, 0.85, "2 bộ nhân", T_AQUA, size=6.0)
    arrow(ax, 1.87, 3.3, 2.72, 3.3, ls="--")
    arrow(ax, 4.37, 3.3, 6.32, 3.3)
    arrow(ax, 8.32, 3.45, 10.47, 3.53, color=S1)
    arrow(ax, 12.72, 2.47, 14.37, 2.47, color=S3)
    for x, y, n in ((5.3, 3.65, 1), (9.35, 3.85, 2), (13.5, 2.82, 3)):
        badge(ax, x, y, n)
    for x, head, body in ((2.75, "① Nạp (DMA)", "mỗi layer một lần,\nxong rồi mới tính"),
                          (7.2, "② Gửi", "mỗi lượt một lần\n(L3: 512 lượt)"),
                          (12.2, "③ Đọc và nhân", "mỗi chu kỳ một word")):
        ax.text(x, 1.1, head, fontsize=6.5, color=INK, va="center", fontweight="bold")
        ax.text(x, 0.45, body, fontsize=6.0, color=INK_2, va="center", linespacing=1.35)
    ax.plot([9.35, 9.35, 13.5, 13.5], [5.45, 5.65, 5.65, 5.45], color=INK, lw=1.1)
    ax.text(11.42, 6.05, "Chỉ ② và ③ chạy cùng lúc: gửi lượt k+1 trong khi tính lượt k", fontsize=6.4, color=INK, ha="center", va="center",
            fontweight="bold")
    save(fig, path)


def fig_bank_queue(path):
    """Reading weight columns by address against taking them out of a queue (illustrative activations)."""
    fig, ax = canvas(7.6, 2.9, 16.6, 6.35)
    acts = [5, 0, 9, 3, 0, 0, 7, 2, 0, 4, 8, 6]
    x0, w = 3.0, 0.8
    ax.text(x0 - 0.15, 5.78, "activation của lượt", fontsize=6.0, color=INK_2, ha="right", va="center")
    for i, a in enumerate(acts):
        ax.add_patch(Rectangle((x0 + i * w + 0.05, 5.5), w - 0.1, 0.56, fc=T_ORANGE if a else SURFACE, ec=INK_2, lw=0.6))
        ax.text(x0 + (i + 0.5) * w, 5.78, str(a), fontsize=6.2, color=INK if a else MUTED, ha="center", va="center")
    n = sum(a != 0 for a in acts)
    for y, title, note, queue in ((3.35, "Hai ngăn", "đọc theo địa chỉ", False), (0.95, "Queue", "lấy ra theo thứ tự", True)):
        ax.text(0.1, y + 0.85, title, fontsize=6.7, color=INK, va="center", fontweight="bold")
        ax.text(0.1, y + 0.42, note, fontsize=5.9, color=INK_2, va="center")
        for i, a in enumerate(acts):
            for r in range(4):
                fc = S1 if a else ("#bdbdbd" if queue else SURFACE)
                ax.add_patch(Rectangle((x0 + i * w + 0.08, y + 0.32 * r), w - 0.16, 0.27, fc=fc, ec=INK_2, lw=0.4))
            if not a:
                ax.text(x0 + (i + 0.5) * w, y + 1.52, "bỏ đi" if queue else "nhảy", fontsize=5.4, color=INK_2, ha="center", va="center")
        cycles = 48 if queue else 4 * n
        ax.text(x0 + 12 * w + 0.25, y + 0.62, f"{cycles} chu kỳ\nđọc weight", fontsize=6.4, color=INK, va="center", fontweight="bold",
                linespacing=1.35)
    ax.text(0.1, 0.3, "Mỗi cột ô là một cột weight (4 word, mức 50 %).  Xanh: word được nhân.  Xám: word phải lấy ra rồi bỏ.  Ví dụ minh hoạ, "
            "8 trong 12 activation khác 0.", fontsize=5.9, color=INK_2, va="center")
    save(fig, path)


def fig_epochs(path, d):
    fig, ax = new_figure(7.4, 2.5)
    style_axes(ax, "y")
    ax.axhline(90.72, color=INK_2, lw=1.0, ls="--")
    ax.text(12.35, 90.95, "model gốc: 90,72 % (đã học 40 vòng)", fontsize=6.2, color=INK_2, ha="right", va="bottom")
    for m in ("nm50_ft", "nm25_sr"):
        v = d["epochs"][m]
        ax.plot(range(1, len(v) + 1), v, color=LEVEL[m], lw=2, marker="o", ms=4.5, mec=SURFACE, mew=0.8, zorder=3)
    a, b = d["epochs"]["nm50_ft"], d["epochs"]["nm25_sr"]
    ax.text(3.25, a[-1] - 0.35, f"Mức 50 %: {num(a[0], 2)} → {num(a[-1], 2)} % sau {len(a)} vòng", fontsize=6.4, color=INK, va="center")
    ax.text(7.7, 87.0, f"Mức 25 %: {num(b[0], 2)} → {num(b[-1], 2)} % sau {len(b)} vòng", fontsize=6.4, color=INK, va="center",
            ha="right")
    ax.axvspan(10.5, 12.4, color="#f4f4f4", zorder=0, lw=0)
    ax.text(5.5, 79.0, "vòng 1–10: vị trí số 0 của mức 25 % còn được đổi", fontsize=6.0, color=INK_2, ha="center", va="center")
    ax.text(11.45, 79.0, "vòng 11–12:\nđã cố định", fontsize=6.0, color=INK_2, ha="center", va="center", linespacing=1.3)
    ax.set_xlim(0.5, 12.4)
    ax.set_ylim(78, 92.6)
    ax.set_xticks(range(1, 13))
    ax.set_yticks([80, 84, 88, 92])
    ax.set_yticklabels([f"{y} %" for y in (80, 84, 88, 92)])
    ax.set_xlabel("vòng học tiếp (epoch)", fontsize=6.6, color=INK_2)
    save(fig, path)


def fig_pe_blocks(path, d):
    """Encoded words of each of the 96 PE blocks of layer L3, sorted, against what the old and the new way send."""
    fig, axes = plt.subplots(1, 3, figsize=(7.6, 2.55), sharey=True, facecolor=SURFACE, dpi=200)
    for ax, m, title in zip(axes, ("nm50_ft", "nm25_sr", "w80_ft"), ("Mức 50 %", "Mức 25 %", "80 % số 0, vị trí tự do")):
        v = sorted(d["facts"]["blocks"][m]["3"], reverse=True)
        style_axes(ax, "y")
        x = range(1, len(v) + 1)
        ax.bar(x, v, width=1.0, color=S1, lw=0)
        ax.bar(x, [max(v) - w for w in v], bottom=v, width=1.0, color="#d9d9d9", lw=0)
        ax.plot([0.5, len(v) + 0.5], [96, 96], color=INK_2, lw=1.1, ls="--")
        ax.plot([0.5, len(v) + 0.5], [max(v)] * 2, color=INK, lw=1.4)
        ax.text(len(v), max(v) + 2, f"cách mới: gửi {max(v)} word", fontsize=6.3, color=INK, ha="right", va="bottom", fontweight="bold")
        ax.text(len(v), 98, "cách cũ: gửi 96 word", fontsize=6.3, color=INK_2, ha="right", va="bottom")
        mean = sum(v) / len(v)
        inside = f"cần {num(min(v), 0)} word" if min(v) == max(v) else f"cần {min(v)} đến {max(v)},\ntrung bình {num(mean, 0)} word"
        ax.text(len(v) / 2, min(v) / 2, inside, fontsize=6.2, color="#ffffff", ha="center", va="center", fontweight="bold", linespacing=1.3)
        ax.set_title(title, fontsize=7.4, color=INK, pad=5)
        ax.set_xlim(0.5, len(v) + 0.5)
        ax.set_ylim(0, 110)
        ax.set_yticks([0, 24, 48, 72, 96])
        ax.set_xticks([1, 32, 64, 96])
    axes[0].set_ylabel("word mỗi PE", fontsize=6.6, color=INK_2)
    axes[1].set_xlabel("96 khối weight của layer L3, xếp từ dài tới ngắn.  Xanh: weight thật, xám: phần đệm của cách mới", fontsize=6.4,
                       color=INK_2)
    fig.subplots_adjust(wspace=0.1)
    save(fig, path)


def fig_training(path, d):
    fig, ax = new_figure(7.6, 2.45)
    style_axes(ax, "x")
    ref = d["acc"]["base"]
    rows = [("nm50_ft", "nm50_os", 1.0), ("nm25_sr", "nm25_os", 0.0)]
    for m, os_, y in rows:
        for k, (v, c, label) in enumerate(((d["acc"][os_], "#c9d3dd", "ngay sau khi đặt số 0"), (d["acc"][m], LEVEL[m], "sau khi học tiếp"))):
            yy = y + (0.2 if k == 0 else -0.2)
            ax.barh(yy, v, height=0.34, color=c)
            wide = v > 40
            ax.text(v + (-1 if wide else 1), yy, f"{label}:  {num(v, 2)} %", va="center", ha="right" if wide else "left", fontsize=6.6,
                    color="#ffffff" if k else INK, fontweight="bold" if k else "normal")
    ax.axvline(ref, color=INK_2, lw=0.9, ls="--")
    ax.text(ref + 0.8, 1.62, f"model gốc: {num(ref, 2)} %", fontsize=6.3, color=INK_2, va="center")
    ax.set_yticks([1, 0], [f"Mức 50 %\n({num(d['zeros']['nm50_ft'])} % bằng 0)", f"Mức 25 %\n({num(d['zeros']['nm25_sr'])} % bằng 0)"],
                  fontsize=6.8, color=INK)
    ax.set_xlim(0, 108)
    ax.set_ylim(-0.5, 1.78)
    ax.set_xticks([0, 20, 40, 60, 80, 100])
    ax.set_xlabel("% ảnh nhận đúng (10.000 ảnh CIFAR-10, phép tính số nguyên của chip)", fontsize=6.6, color=INK_2)
    save(fig, path)


def fig_block(path, d):
    fig, (a, b) = new_figure(7.6, 2.95, 1, 2, gridspec_kw={"width_ratios": [1.0, 1.05]})
    a.set_xlim(0, 11.4)
    a.set_ylim(0, 8.4)
    a.axis("off")
    fills = [0.50] * 4     # level 50 %: every block needs exactly 48 of 96 words (facts.json)
    for title, y0, slot in (("Trước: mỗi PE nhận đủ 96 word", 4.75, 1.0), ("Sau: dài bằng khối dài nhất của layer", 0.55, 0.5)):
        a.text(0.1, y0 + 3.2, title, fontsize=6.6, color=INK, fontweight="bold", va="center")
        for k, f in enumerate(fills):
            y = y0 + 2.2 - k * 0.68
            a.text(0.1, y + 0.23, f"PE {k + 1}", fontsize=6.0, color=INK_2, va="center")
            a.add_patch(Rectangle((1.2, y), 8.2 * slot, 0.46, fc="#ededed", ec=INK_2, lw=0.6))
            a.add_patch(Rectangle((1.2, y), 8.2 * f, 0.46, fc=S1, ec="none"))
        a.text(1.2 + 8.2 * slot + 0.15, y0 + 1.42, f"{int(96 * slot)}\nword", fontsize=6.4, color=INK, va="center", fontweight="bold")
    a.text(1.2, 0.05, "xanh: weight thật   xám: phần đệm vẫn phải gửi", fontsize=5.7, color=INK_2, va="center")
    style_axes(b)
    layers = CONVS[1:]
    series = [("base", LEVEL["base"], "model gốc", "-"), ("w80_ft", S2, "80 % số 0, vị trí tự do", "--"),
              ("nm50_ft", LEVEL["nm50_ft"], "mức 50 %", "-"), ("nm25_sr", LEVEL["nm25_sr"], "mức 25 %", "-")]
    for m, c, name, ls in series:
        v = [d["blocks"][m][i] for i in layers]
        b.plot(range(len(layers)), v, color=c, lw=2, ls=ls, marker="o", ms=3.6, mec=SURFACE, mew=0.6, clip_on=False)
        b.text(*((0, v[0] + 2.4) if m != "w80_ft" else (2.7, 27.2)), name, fontsize=6.1, color=INK, va="bottom")
    b.set_xticks(range(len(layers)), [f"L{i}" for i in layers])
    b.set_ylim(0, 108)
    b.set_yticks([0, 24, 48, 72, 96])
    b.set_ylabel("word mỗi PE mỗi lượt (đo)", fontsize=6.4, color=INK_2)
    fig.subplots_adjust(wspace=0.16)
    save(fig, path)


def l3_passes(model, stage):
    if model == "base" and stage == "on":
        path = [os.path.join(P1, "p16_probe", f) for f in sorted(os.listdir(os.path.join(P1, "p16_probe"))) if f.startswith("base")]
        return p2_model.passes_p16(path[0])
    where = {"on": DESIGN, "pa1": PA1, "pa2": PA2}[stage]
    return p2_model.passes(os.path.join(where, "passes", f"{model}_L3.json"))[0]


def gantt(path, rows, height, xmax, first=100):
    """Measured passes of L3: three consecutive passes on four lanes, the middle one in full colour."""
    fig, ax = new_figure(7.6, height)
    ax.set_facecolor(SURFACE)
    lanes = [("gửi weight", S1), ("gửi activation", S2), ("nhân-cộng (MAC)", S3), ("trả psum", PLUM)]
    y, yt, yl = 0.0, [], []
    for title, model, stage in rows:
        ps = l3_passes(model, stage)
        i = first
        # find a pass whose step is the layer's typical one
        steps = [q["c"] - p["c"] for p, q in zip(ps, ps[1:])]
        typical = sorted(steps)[len(steps) // 2]
        while not (steps[i] == typical and steps[i - 1] == typical):
            i += 1
        t0 = ps[i]["wght_en"][0]
        t0 = min(t0, ps[i]["iact_en"][0])
        mean = (ps[-1]["c"] - ps[0]["c"]) / (len(ps) - 1)
        ax.text(-3, y - 0.95, title, fontsize=6.6, color=INK, va="center", fontweight="bold")
        for k, (name, c) in enumerate(lanes):
            yy = y - 1.75 - k * 0.72
            ax.add_patch(Rectangle((0, yy - 0.29), xmax, 0.58, fc="#f7f7f7", ec="none"))
            ax.text(-3, yy, name, fontsize=5.9, color=INK_2, ha="right", va="center")
            for j in range(i - 2, i + 6):
                p = ps[j]
                span = {0: p["wght_en"], 1: p["iact_en"], 2: (p["c"] + 6, p["c"] + p["mac_end"]),
                        3: (p["c"] + p["mac_end"], p["c"] + (p["tx"] if p["tx"] > p["mac_end"] else p["mac_end"] + 53))}[k]
                a, b = max(span[0] - t0, 0), min(span[1] - t0, xmax)
                if b <= a:
                    continue
                own = j == i
                ax.add_patch(Rectangle((a, yy - 0.29), b - a, 0.58, fc=c if own else PALE[c], ec=SURFACE, lw=0.8))
                if own and b - a > 14:
                    ax.text((a + b) / 2, yy, f"{span[1] - span[0]}", fontsize=5.8, color="#ffffff", ha="center", va="center",
                            fontweight="bold")
        for j in range(i, i + 6):
            x = ps[j]["c"] - t0
            if 0 <= x <= xmax:
                ax.plot([x, x], [y - 1.35, y - 4.3], color=INK, lw=0.9 if j == i else 0.6, ls="-" if j == i else ":")
        ax.text(xmax, y - 0.95, f"một lượt = {num(mean)} chu kỳ", fontsize=6.6, color=INK, ha="right", va="center", fontweight="bold")
        y -= 4.35
    ax.set_xlim(-40, xmax)
    ax.set_ylim(y - 0.55, -0.4)
    ax.set_yticks([])
    ax.set_xticks(range(0, xmax + 1, 50))
    ax.tick_params(colors=INK_2, length=2, labelsize=6.4)
    for s in ("top", "left", "right"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(AXIS)
    ax.set_xlabel("chu kỳ (đo trên RTL, layer L3). Màu đậm: cùng một lượt; màu nhạt: các lượt khác. Vạch đứng: lúc một lượt bắt đầu tính",
                  fontsize=6.3, color=INK_2)
    save(fig, path)


def fig_gantt_block(path):
    gantt(path, [("Model gốc, khối 96 word", "base", "on"), ("Mức 50 %, khối 48 word", "nm50_ft", "on"),
                 ("Mức 25 %, khối 24 word", "nm25_sr", "on")], 4.7, 300)


def fig_gantt_overlap(path):
    gantt(path, [("Mức 50 %, mạch cũ (sau P1)", "nm50_ft", "on"), ("Mức 50 %, chặng 1: gửi activation chồng", "nm50_ft", "pa1"),
                 ("Mức 50 %, chặng 2: gửi cả weight chồng, bắt đầu sớm", "nm50_ft", "pa2"),
                 ("Mức 25 %, chặng 2", "nm25_sr", "pa2")], 6.1, 300)


def fig_banks(path):
    fig, ax = canvas(7.6, 3.05, 16.6, 6.7)

    def panel(x, title, one_bank, swap):
        ax.text(x, 6.4, title, fontsize=6.7, color=INK, fontweight="bold", va="center")
        ax.add_patch(Rectangle((x, 0.75), 4.95, 5.2, fc="#fcfcfc", ec=AXIS, lw=0.8))
        if one_bank:
            box(ax, x + 1.75, 3.0, 1.5, 1.2, "1 ngăn", T_ORANGE, size=6.4)
            box(ax, x + 0.15, 4.75, 2.0, 0.85, "đường gửi\nphải chờ", T_GRAY, size=6.1)
            box(ax, x + 2.85, 4.75, 1.95, 0.85, "MAC đọc\nlượt k", T_AQUA, size=6.1)
            arrow(ax, x + 1.2, 4.75, x + 2.1, 4.22, ls="--")
            arrow(ax, x + 2.9, 4.2, x + 3.7, 4.73)
            ax.text(x + 2.47, 1.85, "Dữ liệu lượt k+1 chỉ được\ngửi khi MAC lượt k đã xong.", fontsize=6.1, color=INK, ha="center",
                    va="center", linespacing=1.4)
            return
        k, a, b = (("k", "ngăn A", "ngăn B") if not swap else ("k+1", "ngăn B", "ngăn A"))
        nxt = "k+1" if not swap else "k+2"
        ya, yb = (3.35, 1.6) if not swap else (1.6, 3.35)
        box(ax, x + 1.75, ya, 1.5, 1.05, f"{a}\n(lượt {k})", "#fbcfb8", size=6.0)
        box(ax, x + 1.75, yb, 1.5, 1.05, f"{b}\n(lượt {nxt})", SURFACE, size=6.0, ls="--")
        box(ax, x + 3.6, 4.85, 1.25, 0.85, "MAC\nđọc", T_AQUA, size=6.1)
        box(ax, x + 0.1, 4.85, 1.25, 0.85, "đường\ngửi ghi", T_BLUE, size=6.1)
        arrow(ax, x + 3.25, ya + 0.55, x + 4.2, 4.83, rad=0.25, color=S3)
        arrow(ax, x + 0.7, 4.83, x + 1.73, yb + 0.55, rad=0.25, color=S1)
        ax.text(x + 2.47, 1.12, "ghi và đọc cùng lúc, khác ngăn", fontsize=6.0, color=INK, ha="center", va="center")
    panel(0.1, "Mạch cũ", True, False)
    panel(5.75, "Mạch mới, lúc tính lượt k", False, False)
    panel(11.4, "Mạch mới, lúc tính lượt k+1", False, True)
    arrow(ax, 10.72, 3.4, 11.38, 3.4)
    ax.text(0.1, 0.3, "Đầu mỗi lượt hai ngăn đổi vai. Chặng 1 làm cho SPad activation, chặng 2 làm thêm cho SPad weight.", fontsize=6.2,
            color=INK, va="center")
    save(fig, path)


def fig_sequencer(path):
    fig, ax = canvas(7.6, 3.1, 16.6, 6.8)
    conds = [(5.15, "Activation của lượt k\nđã gửi hết", T_ORANGE), (3.55, "Weight của lượt k\nđã gửi hết", T_BLUE)]
    for y, text, fc in conds:
        box(ax, 0.1, y, 4.2, 1.2, text, fc, size=6.4)
        arrow(ax, 4.3, y + 0.6, 6.0, 3.95 if y < 5 else 4.3)
    ax.add_patch(Rectangle((0.1, 0.55), 4.2, 2.6, fc="#fcfcfc", ec=INK_2, lw=0.8))
    ax.text(2.2, 2.9, "Lượt k−1 đã xong tới đâu", fontsize=6.0, color=INK_2, ha="center", va="center")
    box(ax, 0.3, 1.75, 3.8, 0.88, "Chặng 1: psum đã về bộ đệm\n(53 chu kỳ sau MAC)", T_PLUM, size=5.9, ls="--")
    box(ax, 0.3, 0.7, 3.8, 0.88, "Chặng 2: mọi PE đã trả psum\n(28 chu kỳ sau MAC)", T_PLUM, size=5.9)
    arrow(ax, 4.3, 1.9, 6.0, 3.6)
    box(ax, 6.0, 3.1, 1.7, 1.7, "đủ cả\n3 cờ?", T_AQUA, size=6.8, bold=True)
    arrow(ax, 7.7, 3.95, 8.8, 3.95, "có")
    box(ax, 8.8, 3.35, 2.6, 1.2, "phát lệnh\nbắt đầu lượt k", T_AQUA, size=6.5, bold=True)
    outs = [(5.3, "48 PE: đổi ngăn, tính lượt k"), (3.4, "Đường gửi: gửi ngay lượt k+1\nvào ngăn vừa trống"), (1.5, "Bộ đệm psum: chuẩn bị\nnhận kết quả lượt k")]
    for y, text in outs:
        box(ax, 12.4, y, 4.1, 1.15, text, SURFACE, size=6.2)
        arrow(ax, 11.4, 3.95, 12.38, y + 0.57)
    ax.plot([10.1, 10.1, 6.85], [3.35, 1.25, 1.25], color=INK_2, lw=0.9)
    arrow(ax, 6.85, 1.25, 6.85, 3.08)
    ax.text(8.5, 1.45, "xoá cả 3 cờ, chờ lượt sau", fontsize=6.0, color=INK_2, ha="center", va="bottom")
    save(fig, path)


# ====================================================================================== 5. results
GROUPS = [("nạp weight", ("load_wght",)), ("chuyển activation", ("convert_iact",)), ("tính", ("compute",)),
          ("ghi ngược", ("writeback",)), ("pooling", ("pooling",)),
          ("còn lại", ("load_iact", "load_config", "load_bias", "load_quant", "readout"))]


# what each measured stage is: banks of the activation / weight SPad in a PE, and what is sent while the PEs compute
CONFIG = {"off": ("1 / 1", "không"), "on": ("1 / 1", "không"), "pa1": ("2 / 1", "activation"), "pa2": ("2 / 2", "activation, weight")}


def fig_phases(path, d):
    """Cycles per phase; the configuration of every run stands beside its bar (words of a block: layers 1-15)."""
    fig, ax = new_figure(7.6, 4.0)
    fig.subplots_adjust(left=0.43, right=0.985, top=0.83, bottom=0.11)
    style_axes(ax, "x")
    columns = [(-0.55, "Khối weight\nmỗi PE, mỗi lượt"), (-0.335, "Số ngăn nhớ\nactivation / weight"), (-0.12, "Gửi cho lượt sau\ntrong lúc PE tính")]
    at = ax.get_yaxis_transform()
    for x, head in columns:
        ax.text(x, 1.15, head, transform=at, ha="center", va="center", fontsize=6.2, color=INK, fontweight="bold")
    y = 0.0
    for m in MODELS:
        stages = ("off", "pa2") if m == "base" else STAGES
        ax.text(-0.775, y - (len(stages) - 1) / 2, LEVEL_VI[m], transform=at, ha="left", va="center", fontsize=6.8, color=INK, fontweight="bold")
        for s in stages:
            block = 96 if s == "off" or m == "base" else d["blocks"][m][3]
            banks, sent = CONFIG[s]
            for (x, _), text in zip(columns, (f"{block} word", banks, sent)):
                ax.text(x, y, text, transform=at, ha="center", va="center", fontsize=6.4, color=INK_2 if text == "không" else INK)
            left = 0
            for g, (name, keys) in enumerate(GROUPS):
                v = sum(d["run"][m, s]["phases"].get(k, {"cycles": 0})["cycles"] for k in keys) / 1000
                ax.barh(y, v, left=left, height=0.7, color=PHASE_COLORS[g], edgecolor=SURFACE, linewidth=0.8, label=name if y == 0 else None)
                if v > 38:
                    ax.text(left + v / 2, y, num(v, 0), ha="center", va="center", fontsize=5.8, color="#ffffff" if g in (0,) else INK)
                left += v
            ax.text(left + 10, y, fmt(d["total"][m, s]), va="center", fontsize=6.4, color=INK, fontweight="bold")
            y -= 1
        ax.plot([-0.775, 1], [y + 0.28, y + 0.28], transform=at, color=AXIS, lw=0.6, clip_on=False)
        y -= 0.45
    ax.set_yticks([])
    ax.set_ylim(y + 0.75, 0.6)
    ax.set_xlim(0, 1090)
    ax.set_xlabel("nghìn chu kỳ cho một ảnh (đo trên RTL)", fontsize=6.6, color=INK_2)
    fig.legend(*ax.get_legend_handles_labels(), frameon=False, fontsize=6.2, ncol=6, loc="upper center", bbox_to_anchor=(0.5, 1.0),
               columnspacing=1.2, handlelength=1.1)
    save(fig, path)


# section 5 names the circuits by what they do; banks of the activation / weight SPad in brackets
SEND_COLOR = {"on": "#b9c6d3", "pa1": "#6fa8e6", "pa2": "#174a8c"}
SEND_NAME = {"on": "không gửi chồng (1 / 1 ngăn)", "pa1": "gửi chồng activation (2 / 1 ngăn)",
             "pa2": "gửi chồng activation và weight (2 / 2 ngăn)"}


def fig_layers(path, d):
    fig, axes = new_figure(7.6, 3.0, 1, 2, sharey=True)
    ramp, names = SEND_COLOR, SEND_NAME
    for ax, m in zip(axes, ("nm50_ft", "nm25_sr")):
        style_axes(ax)
        for k, s in enumerate(("on", "pa1", "pa2")):
            v = [d["pass"][m, s, i] for i in CONVS]
            ax.plot(range(len(CONVS)), v, color=ramp[s], lw=2, marker="o", ms=3.8, mec=SURFACE, mew=0.6, label=names[s], zorder=3 + k)
        ax.axhline(72, color=S2, lw=1.0, ls="--")
        ax.text(12.4, 69, "72: thời gian gửi activation", fontsize=5.9, color=INK_2, ha="right", va="top")
        ax.set_xticks(range(len(CONVS)), [f"L{i}" for i in CONVS])
        ax.set_ylim(0, 195)
        ax.set_title(f"{LEVEL_VI[m]}, khối {d['blocks'][m][3]} word (L0: 96 word)", fontsize=7.2, color=INK)
    axes[0].set_ylabel("chu kỳ mỗi lượt (đo)", fontsize=6.5, color=INK_2)
    fig.subplots_adjust(wspace=0.06, top=0.82)
    fig.legend(*axes[0].get_legend_handles_labels(), frameon=False, fontsize=6.4, ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.0),
               columnspacing=1.6)
    save(fig, path)


def fig_tradeoff(path, d):
    fig, ax = new_figure(7.6, 3.15)
    style_axes(ax, "both")
    for m in MODELS:
        a = d["acc"][m]
        x0, x1 = d["total"][m, "on"] / 1000, d["total"][m, "pa2"] / 1000
        ax.annotate("", xy=(x1 + 6, a), xytext=(x0 - 6, a), arrowprops=dict(arrowstyle="-|>", color=LEVEL[m], lw=1.6))
        ax.plot([x0], [a], "o", ms=7, mfc=SURFACE, mec=LEVEL[m], mew=1.8)
        ax.plot([x1], [a], "o", ms=8, color=LEVEL[m], mec=SURFACE, mew=0.8)
        up = m == "base"                             # the other two stand below their arrow, clear of the numbers of the one above
        block = 96 if up else d["blocks"][m][3]
        ax.text(x1 + 14, a + (0.1 if up else -0.17), f"{LEVEL_VI[m]}, khối {block} word: {change(x1, x0)}", fontsize=6.5, color=INK,
                ha="left", va="bottom" if up else "top")
        ax.text(x1 - 9, a, f"{fmt(d['total'][m, 'pa2'])}\n{num(a, 2)} %", fontsize=6.1, color=INK, ha="right", va="center", linespacing=1.25)
    a, x = d["acc"]["w80_ft"], d["total"]["w80_ft", "on"] / 1000
    ax.plot([x], [a], "D", ms=6, mfc=SURFACE, mec=S2, mew=1.8)
    ax.text(x + 11, a, f"80 % weight bằng 0, vị trí tự do, không gửi chồng\n{fmt(d['total']['w80_ft', 'on'])}, {num(a, 2)} %", fontsize=6.2, color=INK,
            va="center", linespacing=1.25)
    ax.set_xlim(380, 985)
    ax.set_ylim(87.8, 91.2)
    ax.set_yticks([88, 89, 90, 91], ["88 %", "89 %", "90 %", "91 %"])
    ax.set_xlabel("nghìn chu kỳ cho một ảnh (trái là nhanh hơn)\nHình rỗng: không gửi chồng (1 / 1 ngăn).  Vòng đặc: gửi chồng activation và weight (2 / 2 ngăn)", fontsize=6.5, color=INK_2)
    ax.set_ylabel("% ảnh nhận đúng", fontsize=6.6, color=INK_2)
    save(fig, path)


VIVADO = {"names": ["1 / 1", "2 / 1", "2 / 2"], "LUT": [59217, 58576, 58940], "FF": [41594, 41043, 41151],
          "BRAM (khối 36 Kb)": [188, 188, 188], "Độ dư timing (ns)": [0.152, 0.086, 0.107]}


def fig_vivado(path):
    fig, axes = new_figure(7.6, 2.0, 1, 4)
    for ax, key in zip(axes, ("LUT", "FF", "BRAM (khối 36 Kb)", "Độ dư timing (ns)")):
        style_axes(ax)
        v = VIVADO[key]
        bars = ax.bar(range(3), v, width=0.62, color=list(SEND_COLOR.values()))
        for k, x in enumerate(v):
            ax.text(k, x + max(v) * 0.03, num(x, 3) if x < 1 else fmt(x), ha="center", va="bottom", fontsize=6.0, color=INK)
        ax.set_ylim(0, max(v) * 1.2)
        ax.set_yticks([])
        ax.grid(False)
        ax.set_xticks(range(3), VIVADO["names"], fontsize=6.0)
        ax.set_title(key, fontsize=6.8, color=INK)
    fig.subplots_adjust(wspace=0.12, top=0.76)
    fig.legend(bars, list(SEND_NAME.values()), frameon=False, fontsize=6.4, ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.0),
               columnspacing=1.6, handlelength=1.1)
    save(fig, path)


# ====================================================================================== 6. evaluation
def fig_estimates(path, d):
    """One pass of L3 with two activation banks: the proposal's estimate, the design's model, the measurement; and the
    error of every whole-network estimate."""
    fig, (a, b) = new_figure(7.6, 2.6, 1, 2, gridspec_kw={"width_ratios": [1, 1.25]})
    style_axes(a)
    trio = {"nm50_ft": (113, 105.4, d["pass"]["nm50_ft", "pa1", 3]), "nm25_sr": (72, 84.6, d["pass"]["nm25_sr", "pa1", 3])}
    cols, names = ["#dfe5eb", "#8fbdf0", "#174a8c"], ["đề xuất 17/12", "thiết kế 23/12", "đo 23/12"]
    for g, m in enumerate(("nm50_ft", "nm25_sr")):
        for k, v in enumerate(trio[m]):
            x = g * 3.6 + k
            a.bar(x, v, width=0.9, color=cols[k], label=names[k] if g == 0 else None)
            a.text(x, v + 2, num(v, 0 if k == 0 else 1), ha="center", fontsize=6.2, color=INK)
    a.set_xticks([1, 4.6], ["Mức 50 %", "Mức 25 %"], fontsize=6.6)
    a.set_yticks([])
    a.grid(False)
    a.set_ylim(0, 150)
    a.set_title("Một lượt L3 khi có hai ngăn activation (chu kỳ)", fontsize=6.8, color=INK)
    a.legend(frameon=False, fontsize=5.9, ncol=3, loc="upper center", columnspacing=0.9, handlelength=1.0, handletextpad=0.4)
    style_axes(b, "x")
    base = d["total"]["base", "off"]
    est = {"nm50_ft": 639430 * base / 931228, "nm25_sr": 538655 * base / 931228}
    items = []
    for stage, name in (("on", "P1"), ("pa1", "P2 chặng 1"), ("pa2", "P2 chặng 2")):
        for m in ("nm50_ft", "nm25_sr"):
            e = est[m] if stage == "on" else d["model"][stage][m]
            items.append((f"{name}, {LEVEL_VI[m].lower()}", 100 * (d["total"][m, stage] - e) / e, LEVEL[m]))
    for k, (name, v, c) in enumerate(items):
        b.barh(-k, v, height=0.6, color=c)
        b.text(v + (0.06 if v >= 0 else -0.06), -k, (signed(v, 2) if abs(v) >= 0.005 else "0,00 %"), va="center", ha="left" if v >= 0 else "right", fontsize=6.2, color=INK)
    b.axvline(0, color=INK_2, lw=0.8)
    b.set_yticks([-k for k in range(6)], [i[0] for i in items], fontsize=6.2, color=INK)
    b.set_xlim(-2, 2)
    b.set_xticks([-2, -1, 0, 1, 2], ["−2 %", "−1 %", "0", "+1 %", "+2 %"])
    b.set_title("Cả mạng: số đo lệch bao nhiêu so với ước lượng", fontsize=6.8, color=INK)
    fig.subplots_adjust(wspace=0.55)
    save(fig, path)


# ====================================================================================== 7. drawbacks, 8. next
def fig_left(path, d):
    """After stage 2: where the cycles are and how much of the compute time the multipliers work."""
    fig, ax = canvas(7.6, 2.75, 16.6, 6.05)
    x0, w, h = 2.0, 14.4, 1.25
    short = {"nạp weight": "nạp\nweight", "chuyển activation": "chuyển\nactivation", "ghi ngược": "ghi\nngược"}
    for m, y in (("nm50_ft", 3.6), ("nm25_sr", 0.55)):
        run, tot = d["run"][m, "pa2"], d["total"][m, "pa2"]
        ax.text(0.1, y + 0.85, LEVEL_VI[m], fontsize=6.9, color=INK, fontweight="bold", va="center")
        ax.text(0.1, y + 0.4, fmt(tot), fontsize=6.1, color=INK_2, va="center")
        x, loads = x0, 0
        for g, (name, keys) in enumerate(GROUPS):
            f = sum(run["phases"].get(k, {"cycles": 0})["cycles"] for k in keys) / tot
            if name == "tính":
                share = d["mac_share"][m, "pa2"] / 100
                for a, b, c, text in ((0, share, S3, f"bộ nhân\nlàm việc\n{num(100 * f * share, 0)} %"),
                                      (share, 1, PALE[S3], f"bộ nhân chờ gửi activation và trả psum\n{num(100 * f * (1 - share), 0)} %")):
                    ax.add_patch(Rectangle((x + f * w * a, y), f * w * (b - a), h, fc=c, ec=SURFACE, lw=0.8))
                    ax.text(x + f * w * (a + b) / 2, y + h / 2, text, fontsize=5.9, color=INK, ha="center", va="center", linespacing=1.25)
            else:
                ax.add_patch(Rectangle((x, y), f * w, h, fc=PHASE_COLORS[g], ec=SURFACE, lw=0.8))
                if name in short:
                    ax.text(x + f * w / 2, y + h / 2, f"{short[name]}\n{num(100 * f, 0)} %", fontsize=5.6, linespacing=1.25,
                            color="#ffffff" if g == 0 else INK, ha="center", va="center")
                if name in ("nạp weight", "chuyển activation"):
                    loads += f * w
            x += f * w
        ax.text(x0 + w, y - 0.22, "pooling, còn lại 3 %", fontsize=5.7, color=INK, ha="right", va="center")
        for a, b, text in ((x0, x0 + loads, "chạy trước, chưa chồng lên pha tính"),):
            ax.plot([a, a, b, b], [y + h + 0.1, y + h + 0.24, y + h + 0.24, y + h + 0.1], color=INK_2, lw=0.8)
            ax.text(a, y + h + 0.5, text, fontsize=5.9, color=INK, va="center")
    save(fig, path)


def fig_roadmap(path):
    fig, ax = canvas(7.6, 3.5, 16.6, 7.6)
    items = [("P0", "Quy tắc cột,\nhọc tiếp", "✓ xong 21/12", DONE, "-"), ("P1", "Khối weight ngắn", "✓ xong 22/12", DONE, "-"),
             ("P2", "Hai ngăn nhớ,\nchồng lượt", "✓ đo xong 24/12\nchờ bật mặc định", DONE, "-"),
             ("P4", "Gửi activation\nnhanh hơn", "→ việc tiếp theo", T_ORANGE, "-")]
    for k, (name, text, state, fc, ls) in enumerate(items):
        x = 0.1 + k * 4.2
        box(ax, x, 4.35, 3.5, 2.75, "", fc, ls=ls)
        ax.text(x + 1.75, 6.65, name, fontsize=8.5, color=INK, fontweight="bold", ha="center", va="center")
        ax.text(x + 1.75, 5.8, text, fontsize=6.4, color=INK, ha="center", va="center", linespacing=1.3)
        ax.text(x + 1.75, 4.85, state, fontsize=6.2, color=INK, ha="center", va="center", fontweight="bold", linespacing=1.3)
        if k < 3:
            arrow(ax, x + 3.5, 5.72, x + 4.2, 5.72)
    box(ax, 4.3, 0.75, 5.0, 2.35, "P3: giữ weight trong PE\n\nTạm bỏ: weight nay gửi song song,\nkhông còn làm lượt dài thêm", T_GRAY, size=6.2)
    box(ax, 10.3, 0.75, 5.9, 2.35, "P0c: đổi nhãn filter, quy tắc lồng nhau\n\nChỉ làm khi cần chạy trên bản dựng\ncó số PE khác", SURFACE, size=6.2, ls="--")
    arrow(ax, 10.25, 4.33, 7.4, 3.13, ls="--")
    arrow(ax, 11.3, 4.33, 12.9, 3.13, ls="--")
    ax.text(0.1, 1.95, "Nhánh phụ trong\nkế hoạch", fontsize=6.4, color=INK_2, va="center", linespacing=1.3)
    save(fig, path)


def fig_next(path, d):
    """What the model expects of P4 on top of P2 stage 2."""
    fig, ax = new_figure(7.6, 2.25)
    style_axes(ax, "x")
    rows = [("Hiện tại (đo)", lambda m: d["total"][m, "pa2"], 1.0), ("Gửi nối đuôi (mô hình)", lambda m: d["model"]["pa3"][m], 0.45),
            ("P4: gửi activation nhanh gấp đôi (mô hình)", lambda m: d["model"]["p4"][m], 0.45)]
    ticks, labels = [], []
    for k, (name, f, alpha) in enumerate(rows):
        for j, m in enumerate(("nm50_ft", "nm25_sr")):
            y = -k * 1.15 - j * 0.42
            v = f(m)
            ax.barh(y, v / 1000, height=0.38, color=LEVEL[m], alpha=alpha, hatch=None if alpha == 1 else "////", edgecolor=SURFACE, linewidth=0,
                    label=LEVEL_VI[m] if k == 0 else None)
            now = d["total"][m, "pa2"]
            ax.text(v / 1000 + 5, y, fmt(v) + ("" if v == now else f"  ({change(v, now)})"), va="center", fontsize=6.3, color=INK)
        ticks.append(-k * 1.15 - 0.21)
        labels.append(name)
    ax.set_yticks(ticks, labels, fontsize=6.5, color=INK)
    ax.set_xlim(0, 640)
    ax.set_xlabel("nghìn chu kỳ cho một ảnh; trong ngoặc: so với hiện tại. Cột gạch chéo: số của mô hình, chưa đo", fontsize=6.4, color=INK_2)
    ax.legend(frameon=False, fontsize=6.4, loc="lower right")
    save(fig, path)


def figures(out_dir, tag, d):
    os.makedirs(out_dir, exist_ok=True)
    p = {k: os.path.join(out_dir, f"{k}_{tag}.png") for k in (
        "tung_buoc", "thuat_toan", "ban_do", "thoi_gian", "he_thong", "suc_chua", "vung_pe", "nhom_cot", "word", "quy_tac",
        "cuoi_cot", "hoc_tiep", "qua_vong",
        "khoi_weight", "khoi_tung_pe", "ba_duong", "ngan_queue", "luot_p1", "hai_ngan",
        "dieu_phoi", "luot_p2", "theo_pha", "theo_layer", "danh_doi", "vivado", "uoc_luong", "con_lai", "lo_trinh", "tiep_theo")}
    fig_stages(p["tung_buoc"], d)
    fig_status(p["ban_do"])
    fig_timeline(p["thoi_gian"])
    fig_system(p["he_thong"])
    fig_algorithm(p["thuat_toan"])
    fig_capacity(p["suc_chua"])
    fig_zones(p["vung_pe"])
    fig_groups(p["nhom_cot"])
    fig_word(p["word"])
    fig_column_end(p["cuoi_cot"])
    fig_transfers(p["ba_duong"])
    fig_bank_queue(p["ngan_queue"])
    fig_rule(p["quy_tac"])
    fig_training(p["hoc_tiep"], d)
    fig_epochs(p["qua_vong"], d)
    fig_block(p["khoi_weight"], d)
    fig_pe_blocks(p["khoi_tung_pe"], d)
    fig_gantt_block(p["luot_p1"])
    fig_banks(p["hai_ngan"])
    fig_sequencer(p["dieu_phoi"])
    fig_gantt_overlap(p["luot_p2"])
    fig_phases(p["theo_pha"], d)
    fig_layers(p["theo_layer"], d)
    fig_tradeoff(p["danh_doi"], d)
    fig_vivado(p["vivado"])
    fig_estimates(p["uoc_luong"], d)
    fig_left(p["con_lai"], d)
    fig_roadmap(p["lo_trinh"])
    fig_next(p["tiep_theo"], d)
    plt.close("all")
    return p


if __name__ == "__main__":
    D = data()
    print({k: v for k, v in D["total"].items()})
    print(D["acc"], D["zeros"], D["mac_share"], D["model"])
    figures(sys.argv[1], "2026-12-25", D)
