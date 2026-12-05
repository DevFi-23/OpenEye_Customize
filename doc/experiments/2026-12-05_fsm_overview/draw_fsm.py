"""draw_fsm.py: end-to-end block diagram of the control of OpenEye (dev after a4aa913): the main FSM of OpenEye_FPGA.v
(load phases, compute, write-back / read-out, pooling), the engines that run in parallel during the compute phase (weight
send, 4 iact_stream_constructors, the psum FSM of psum_pipeline.v) and the pass FSM of every PE (pe_ctrl of pe_b). State
names and transitions are taken from the RTL (fsm_current_state / fsm_psum_current_state assignments). From the
repository root:  ~/tools/docenv/bin/python doc/experiments/2026-12-05_fsm_overview/draw_fsm.py"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "fsm_end_to_end.png")
SURFACE, INK, INK_2, GRAY = "#fcfcfb", "#0b0b0b", "#52514e", "#9b9a95"
LOAD, COMP, PSUM, PE, POOL, DMA = "#e8f0fb", "#e9f6ef", "#f3effa", "#fdf3e7", "#f6f6f4", "#fde9e7"
BLUE, GREEN, PURPLE, ORANGE, RED = "#2a78d6", "#1baf7a", "#7a5bc7", "#eb6834", "#c0392b"


def box(ax, x, y, w, h, title, sub="", fc="white", ec=INK_2, size=7.2, bold=True, lw=1.1):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.06", fc=fc, ec=ec, lw=lw))
    if sub:
        ax.text(x + w / 2, y + h * 0.64, title, ha="center", va="center", fontsize=size, color=INK,
                fontweight="bold" if bold else "normal")
        ax.text(x + w / 2, y + h * 0.28, sub, ha="center", va="center", fontsize=size - 1.0, color=INK_2,
                linespacing=1.15)
    else:
        ax.text(x + w / 2, y + h / 2, title, ha="center", va="center", fontsize=size, color=INK,
                fontweight="bold" if bold else "normal", linespacing=1.2)


def arrow(ax, x0, y0, x1, y1, color=INK_2, ls="-", lw=1.1, rad=0.0, text=None, tx=None, ty=None, tsize=6.4,
          tcolor=None):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                arrowprops=dict(arrowstyle="-|>", color=color, lw=lw, ls=ls, connectionstyle=f"arc3,rad={rad}",
                                shrinkA=1, shrinkB=1))
    if text:
        ax.text(tx if tx is not None else (x0 + x1) / 2, ty if ty is not None else (y0 + y1) / 2, text,
                ha="center", va="center", fontsize=tsize, color=tcolor or color,
                bbox=dict(fc=SURFACE, ec="none", pad=0.6))


def path(ax, pts, color=INK_2, ls="-", lw=1.1):
    """Polyline through pts, arrow head on the last segment."""
    for (x0, y0), (x1, y1) in zip(pts[:-2], pts[1:-1]):
        ax.plot([x0, x1], [y0, y1], color=color, ls=ls, lw=lw, solid_capstyle="round")
    arrow(ax, pts[-2][0], pts[-2][1], pts[-1][0], pts[-1][1], color=color, ls=ls, lw=lw)


def main():
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig, ax = plt.subplots(figsize=(16, 11.2), dpi=170)
    fig.patch.set_facecolor(SURFACE)
    ax.set_facecolor(SURFACE)
    ax.set_xlim(0, 16)
    ax.set_ylim(0, 11.2)
    ax.axis("off")
    ax.text(8, 10.9, "OpenEye (dev, pe_b): FSM end to end của một lần suy luận", ha="center", fontsize=12.5,
            fontweight="bold", color=INK)
    ax.text(8, 10.58, "Mỗi layer đi một vòng qua FSM chính; trong pha tính, 4 khối chạy song song (khung xanh lá); "
            "giữa các layer và giữa các pha nạp là tuần tự", ha="center", fontsize=8.5, color=INK_2)

    # ---------------------------------------------------------------- host / DMA lane
    box(ax, 0.2, 9.55, 15.6, 0.65, "", fc=DMA, ec=RED, lw=0.9)
    ax.text(0.35, 9.875, "Host (Python) ↔ DMA 64 bit", ha="left", va="center", fontsize=8, fontweight="bold",
            color=RED)
    ax.text(5.05, 9.875, "vào: cấu hình, cấu hình router, activation (layer đầu), weight, bias, bảng lượng tử, bảng "
            "hàm kích hoạt (mỗi word 1 chu kỳ)", ha="left", va="center", fontsize=7.2, color=INK_2)
    ax.text(15.65, 9.875, "ra: kết quả layer cuối", ha="right", va="center", fontsize=7.2, color=INK_2)

    # ---------------------------------------------------------------- main FSM: load phases (row A)
    box(ax, 0.2, 7.35, 15.6, 2.0, "", fc="#f4f7fc", ec=BLUE, lw=0.9)
    ax.text(0.35, 9.12, "FSM chính (OpenEye_FPGA.v) · các pha nạp: tuần tự, lần lượt nhận word DMA", ha="left",
            fontsize=8, fontweight="bold", color=BLUE)
    yA, hA, wA = 7.75, 0.95, 1.62
    xs = [0.35 + i * 1.93 for i in range(8)]
    names = [("IDLE", "chờ host"), ("GET_PARAMETERS", "cấu hình layer"), ("GET_ROUTER_CONFIG", "cấu hình router"),
             ("GET_IACT", "activation vào\nbộ đệm (layer đầu)"), ("GET_WGHT", "weight vào\nwght_buffer"),
             ("GET_BIAS", "bias vào\nbộ đệm psum"), ("GET_QUANTIZE", "bảng lượng tử"),
             ("GET_ACTIVATION", "bảng SiLU /\nhard-swish (nếu có)")]
    for x, (t, s) in zip(xs, names):
        box(ax, x, yA, wA, hA, t, s, fc=LOAD, ec=BLUE, size=7.0)
    for i in range(7):
        arrow(ax, xs[i] + wA, yA + hA / 2, xs[i + 1], yA + hA / 2, color=BLUE)
    # skip paths
    arrow(ax, xs[2] + wA * 0.5, yA + hA, xs[4] + wA * 0.5, yA + hA, color=GRAY, ls="--", rad=-0.35,
          text="skipIact", tx=(xs[3] + wA * 0.5), ty=yA + hA + 0.33)
    arrow(ax, xs[4] + wA * 0.62, yA + hA, xs[6] + wA * 0.5, yA + hA, color=GRAY, ls="--", rad=-0.35,
          text="skipPsum", tx=(xs[5] + wA * 0.55), ty=yA + hA + 0.33)

    # ---------------------------------------------------------------- main FSM: compute (row B)
    box(ax, 0.2, 4.55, 15.6, 2.55, "", fc="#f2faf6", ec=GREEN, lw=0.9)
    ax.text(0.35, 6.88, "FSM chính · pha tính của layer", ha="left", fontsize=8, fontweight="bold", color=GREEN)
    yB, hB = 5.55, 1.0
    box(ax, 0.35, yB, 1.75, hB, "START_CONVERTER", "chờ 4 bộ chuyển đổi\nactivation rảnh", fc=COMP, ec=GREEN,
        size=7.0)
    box(ax, 2.45, yB, 1.75, hB, "CONVERT_IACT", "bộ chuyển đổi đọc\nbộ đệm activation", fc=COMP, ec=GREEN, size=7.0)
    box(ax, 4.55, yB, 1.75, hB, "WAIT_CYCLE", "xả pipeline 64 chu kỳ,\nbắn send_data", fc=COMP, ec=GREEN, size=7.0)
    box(ax, 6.75, yB + 0.55, 2.2, 0.85, "WAIT_FOR_RESULTS", "layer cuối: kết quả ra DMA", fc=COMP, ec=GREEN,
        size=7.0)
    box(ax, 6.75, yB - 0.65, 2.2, 0.85, "RECEIVE_PSUMS_TO_IACT", "layer có layer sau: ghi ngược", fc=COMP, ec=GREEN,
        size=6.8)
    arrow(ax, 2.1, yB + hB / 2, 2.45, yB + hB / 2, color=GREEN)
    arrow(ax, 4.2, yB + hB / 2, 4.55, yB + hB / 2, color=GREEN)
    arrow(ax, 6.3, yB + hB / 2, 6.75, yB + 0.97, color=GREEN)
    arrow(ax, 6.3, yB + hB / 2, 6.75, yB - 0.22, color=GREEN)
    # from load row to compute row
    gy = 7.22
    path(ax, [(xs[7] + wA * 0.5, yA), (xs[7] + wA * 0.5, gy), (1.22, gy), (1.22, yB + hB)], color=BLUE)
    ax.plot([xs[6] + wA * 0.5, xs[6] + wA * 0.5], [yA, gy], color=GRAY, ls="--", lw=1.1)
    ax.text(xs[6] + wA * 0.5 - 0.08, gy + 0.11, "không có bảng hàm kích hoạt: GET_QUANTIZE → START_CONVERTER",
            fontsize=6.2, color=GRAY, ha="right", va="bottom")

    # parallel engines frame
    px, py, pw, ph = 9.25, 4.7, 6.4, 2.3
    ax.add_patch(FancyBboxPatch((px, py), pw, ph, boxstyle="round,pad=0.02,rounding_size=0.08", fc="white",
                                ec=GREEN, lw=1.6, ls="--"))
    ax.text(px + 0.12, py + ph - 0.18, "Trong lúc FSM chính chờ: 4 khối chạy song song, lặp theo lượt",
            fontsize=7.4, fontweight="bold", color=GREEN, va="center")
    box(ax, px + 0.15, py + 1.3, 1.95, 0.55, "Gửi weight", "wght_buffer → router weight", fc=LOAD, ec=BLUE,
        size=6.8)
    box(ax, px + 0.15, py + 0.6, 1.95, 0.55, "Gửi activation", "4 iact_stream_constructor", fc=LOAD, ec=BLUE,
        size=6.8)
    box(ax, px + 2.35, py + 0.6, 1.75, 1.25, "48 PE (pe_ctrl)", "IDLE → RUN → WAIT\n→ SEND → IDLE\n(EMPTY nếu lượt\ntoàn số 0)",
        fc=PE, ec=ORANGE, size=6.8)
    box(ax, px + 4.35, py + 0.6, 1.9, 1.25, "FSM psum", "psum_pipeline.v:\nđưa bias / psum cũ vào,\nnhận tổng mới, "
        "ghi lại\nbộ đệm psum", fc=PSUM, ec=PURPLE, size=6.8)
    arrow(ax, px + 2.1, py + 1.57, px + 2.35, py + 1.45, color=BLUE)
    arrow(ax, px + 2.1, py + 0.87, px + 2.35, py + 1.0, color=BLUE)
    arrow(ax, px + 4.1, py + 1.45, px + 4.35, py + 1.45, color=PURPLE, text="psum", tx=px + 4.22, ty=py + 1.62,
          tsize=6)
    arrow(ax, px + 4.35, py + 1.0, px + 4.1, py + 1.0, color=PURPLE, text="psum vào", tx=px + 4.22, ty=py + 0.83,
          tsize=6)
    ax.text(px + 0.15, py + 0.22, "Một lượt: gửi weight ∥ gửi activation → PE tính → psum đi lên cột PE, cộng vào bộ "
            "đệm psum.\nPE nhận dữ liệu lượt kế chỉ khi đã ở WAIT (không đệm đôi): lúc gửi weight các PE đứng chờ.",
            fontsize=6.4, color=INK_2, va="center", linespacing=1.3)
    arrow(ax, 8.95, yB + 0.4, px, py + 1.2, color=GREEN, ls="--", lw=1.0)

    # back to next layer
    ny = 7.52
    path(ax, [(7.85, yB - 0.65), (7.85, 4.65), (0.27, 4.65), (0.27, ny), (xs[1] + wA * 0.5, ny),
              (xs[1] + wA * 0.5, yA)], color=INK, lw=1.2)
    ax.text(3.6, 4.74, "layer kế → GET_PARAMETERS (activation của nó đã nằm sẵn trong bộ đệm)", fontsize=6.5,
            color=INK, ha="center", va="bottom")
    ax.text(8.95, yB + 1.45, "xong: chờ lần suy luận kế", fontsize=6.2, color=INK_2, ha="right", va="bottom")

    # ---------------------------------------------------------------- psum FSM detail (row C)
    box(ax, 0.2, 2.35, 15.6, 2.0, "", fc="#f8f6fc", ec=PURPLE, lw=0.9)
    ax.text(0.35, 4.12, "FSM psum (psum_pipeline.v) · chạy song song với FSM chính", ha="left", fontsize=8,
            fontweight="bold", color=PURPLE)
    yC, hC, wC = 2.75, 0.95, 1.85
    cx = [0.35, 2.55, 4.75, 6.95, 9.3]
    cn = [("PSUM_IDLE", "nhận bias (GET_BIAS);\nchờ lệnh tính"), ("WAIT_TO_SEND\n_READY_SIGNAL", "chờ dữ liệu tới PE"),
          ("CALCULATE_PSUM", "đưa psum cũ / bias\nvào chuỗi PE"), ("PSUM_GET_RESULTS", "nhận tổng mới,\nghi bộ đệm psum"),
          ("WAIT_FOR_SENDING\n_RESULTS", "hết các lượt của\nkhối output")]
    for x, (t, s) in zip(cx, cn):
        box(ax, x, yC, wC, hC, t, s, fc=PSUM, ec=PURPLE, size=6.8)
    for i in range(4):
        arrow(ax, cx[i] + wC, yC + hC / 2, cx[i + 1], yC + hC / 2, color=PURPLE)
    arrow(ax, cx[3] + wC * 0.5, yC, cx[1] + wC * 0.5, yC, color=PURPLE, rad=-0.18, text="còn lượt / nhóm channel",
          tx=cx[2] + wC * 0.5, ty=yC - 0.27, tsize=6.4)
    box(ax, 11.6, yC + 0.5, 2.05, 0.7, "PSUM_SEND_RESULTS", "layer cuối: ra DMA", fc=PSUM, ec=PURPLE, size=6.6)
    box(ax, 11.6, yC - 0.25, 2.05, 0.7, "SEND_PSUM_TO_IACT", "lượng tử + hàm kích hoạt", fc=PSUM, ec=PURPLE,
        size=6.6)
    arrow(ax, cx[4] + wC, yC + hC / 2, 11.6, yC + 0.85, color=PURPLE)
    arrow(ax, cx[4] + wC, yC + hC / 2, 11.6, yC + 0.1, color=PURPLE)
    box(ax, 14.0, yC - 0.25, 1.7, 1.45, "→ bộ đệm\nactivation", "input của layer sau\n(main FSM ở\nRECEIVE_PSUMS\n_TO_IACT)",
        fc=COMP, ec=GREEN, size=6.6)
    arrow(ax, 13.65, yC + 0.1, 14.0, yC + 0.3, color=GREEN)

    # ---------------------------------------------------------------- pooling + PE detail (row D)
    box(ax, 0.2, 0.2, 7.7, 1.95, "", fc=POOL, ec=GRAY, lw=0.9)
    ax.text(0.35, 1.93, "Layer pooling (tuần tự, không dùng PE)", ha="left", fontsize=8, fontweight="bold",
            color=INK_2)
    box(ax, 0.35, 0.55, 2.2, 0.95, "GET_ROUTER_CONFIG\n→ GET_QUANTIZE", "", fc=LOAD, ec=BLUE, size=6.6)
    box(ax, 2.95, 0.55, 2.1, 0.95, "MAXPOOLING_READ", "đọc nhóm 2 × 2 từ\nbộ đệm activation", fc=POOL, ec=GRAY,
        size=6.6)
    box(ax, 5.45, 0.55, 2.3, 0.95, "MAXPOOLING_SEND\n/ _WAIT", "ghi max lại bộ đệm;\nxong → GET_PARAMETERS", fc=POOL,
        ec=GRAY, size=6.6)
    arrow(ax, 2.55, 1.02, 2.95, 1.02, color=GRAY)
    arrow(ax, 5.05, 1.02, 5.45, 1.02, color=GRAY)
    arrow(ax, 6.6, 0.55, 4.0, 0.55, color=GRAY, rad=-0.18, text="lặp tới hết ảnh", tx=5.3, ty=0.36, tsize=6.2)

    box(ax, 8.1, 0.2, 7.7, 1.95, "", fc="#fefaf4", ec=ORANGE, lw=0.9)
    ax.text(8.25, 1.93, "Trong mỗi PE (pe_b): pipeline, 1 beat mỗi chu kỳ", ha="left", fontsize=8, fontweight="bold",
            color=ORANGE)
    pe = [("pe_iact_unit", "token {giá trị,\ncột, last}"), ("pe_wght_unit", "beat {iact, 2 weight,\n2 địa chỉ psum}"),
          ("pe_mac_unit", "nhân, cộng,\nghi psum ở t + 2")]
    for i, (t, s) in enumerate(pe):
        box(ax, 8.3 + i * 2.5, 0.5, 2.1, 1.05, t, s, fc=PE, ec=ORANGE, size=6.8)
        if i < 2:
            arrow(ax, 8.3 + i * 2.5 + 2.1, 1.02, 8.3 + (i + 1) * 2.5, 1.02, color=ORANGE)
    ax.text(11.9, 0.3, "pe_ctrl chỉ điều khiển đầu / cuối lượt; trong lượt ba khối chạy chồng nhau theo pipeline",
            ha="center", fontsize=6.3, color=INK_2)

    fig.tight_layout()
    fig.savefig(OUT, facecolor=fig.get_facecolor())
    print("wrote", OUT)


if __name__ == "__main__":
    main()
