#!/usr/bin/env python3
# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Weekly progress report no. 10 (Vietnamese Word document, 2026-12-25): the N:M0 proposal of 2026-12-17 step by step, what
was built since (P0, P1, P2 stages 1 and 2), the measured results at both levels of weight zeros, an assessment of the
proposal, the drawbacks and the next steps of plan.md. Data and figures: report_2026_12_25_figures.py.

    ~/tools/docenv/bin/python tools/report/make_progress_report_2026-12-25.py [--figures]
Output: doc/reports/2026-12-25_TienDo/BaoCao_TienDo_OpenEye_2026-12-25.docx and the figure PNGs next to it.
"""

import json
import os
import sys

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import report_2026_12_25_figures as fig  # noqa: E402
from make_progress_report import bullets, para, table  # noqa: E402

nm, fmt, num, change = fig.nm, fig.fmt, fig.num, fig.change
pic, sec, resolve, note, code = nm.pic, nm.sec, nm.resolve, nm.note, nm.code
OUT_DIR = os.path.join(fig.REPO, "doc", "reports", "2026-12-25_TienDo")
OUT = os.path.join(OUT_DIR, "BaoCao_TienDo_OpenEye_2026-12-25.docx")
TAG = "2026-12-25"
ACT_ROUND = os.path.join(fig.EXP, "2026-12-11_act_round", "rtl", "vgg_10_0.json")     # original model, build (1,0)


def lead(doc, head, text):
    """A paragraph with a bold lead-in."""
    return para(doc, text, bold_prefix=head + " ")


def tighten(doc):
    """Less white space: small gaps after pictures and tables, tables not split over two pages, no line break before %."""
    for t in doc.element.body.iter(qn("w:t")):
        if t.text and " %" in t.text:
            t.text = t.text.replace(" %", "\u00a0%")
    for p in doc.paragraphs:
        if p._p.findall(".//" + qn("w:drawing")):
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.keep_with_next = True
        elif not p.text.strip():
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = Pt(8)
    for t in doc.tables:
        for i, row in enumerate(t.rows):
            for cell in row.cells:
                for p in cell.paragraphs:
                    p.paragraph_format.space_after = Pt(0)
                    p.paragraph_format.keep_with_next = i + 1 < len(t.rows)


def build(only_figures=False):
    d = fig.data()
    nm.FIG_PATHS.update(fig.figures(OUT_DIR, TAG, d))
    if only_figures:
        return
    T, A, Z = d["total"], d["acc"], d["zeros"]
    n50, n25 = "nm50_ft", "nm25_sr"
    b0 = T["base", "off"]
    phase = lambda m, s, p: d["run"][m, s]["phases"][p]["cycles"]    # noqa: E731
    both = lambda f: f"{f(n50)} / {f(n25)}"                           # noqa: E731
    dense10 = json.load(open(ACT_ROUND))["total_cycles"]
    step = d["pass"]

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Times New Roman"
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    style.font.size = Pt(12)
    style.paragraph_format.space_after = Pt(6)
    for section in doc.sections:
        section.left_margin = section.right_margin = Cm(2.2)
        section.top_margin = section.bottom_margin = Cm(2.0)
    title = doc.add_heading("BÁO CÁO TIẾN ĐỘ HẰNG TUẦN (LẦN 10)", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = sub.add_run("Đề xuất giới hạn số weight khác 0 trong mỗi cột của PE:\nđã triển khai tới đâu, đạt được gì, còn thiếu gì")
    r.bold = True
    r.font.size = Pt(14)
    info = doc.add_paragraph()
    info.alignment = WD_ALIGN_PARAGRAPH.CENTER
    info.add_run("Người thực hiện: Nguyễn Ngọc Trường Phi\nNgày: 25/12/2026 (báo cáo tuần trước: 11/12/2026; đề xuất: 17/12/2026)\n"
                 "Mã nguồn: github.com/DevFi-23/OpenEye_Customize (nhánh dev, public)").font.size = Pt(11)

    # ------------------------------------------------------------------------------------------------------------ 1
    sec(doc, "Tóm tắt", 1, "tom_tat")
    bullets(doc, [
        "Đề xuất ngày 17/12: buộc mỗi cột weight của một PE chỉ được có tối đa 8 (mức 50 %) hoặc 4 (mức 25 %) giá trị khác 0 "
        "trong 16 vị trí. Nhờ vậy khối weight gửi tới mỗi PE ngắn lại, thay vì luôn dài như khi không có số 0 nào.",
        "Đã triển khai: 11 trong 12 bước. Bước 12 (sửa RTL) làm xong phần chính và bỏ phần còn lại vì không còn cần. Bước 5 "
        "chưa làm, chỉ cần khi chạy trên bản dựng có số PE khác.",
        f"Kết quả trên VGG16-narrow: một ảnh từ {fmt(b0)} chu kỳ còn {fmt(T[n50, 'pa2'])} ở mức 50 % "
        f"({change(T[n50, 'pa2'], b0)}) và {fmt(T[n25, 'pa2'])} ở mức 25 % ({change(T[n25, 'pa2'], b0)}). Độ chính xác "
        f"{num(A['base'], 2)} % còn {num(A[n50], 2)} % và {num(A[n25], 2)} %. RTL cho kết quả đúng từng bit.",
        "Đánh giá: đề xuất đúng hướng, số đo cả mạng lệch ước lượng không quá 1,1 %. Một ước lượng cho phần RTL bị sai vì bỏ "
        "sót việc trả kết quả tạm; thiết kế đã sửa lại trước khi làm.",
        f"Nhược điểm lớn nhất hiện nay: mỗi lượt vẫn mất 72 chu kỳ để gửi activation. Vì vậy hai mức có pha tính bằng nhau, và "
        f"bộ nhân chỉ làm việc {num(d['mac_share'][n50, 'pa2'], 0)} % (mức 50 %) và {num(d['mac_share'][n25, 'pa2'], 0)} % (mức 25 %) "
        "thời gian của pha tính.",
        "Bước tiếp theo theo kế hoạch: quyết định bật mạch mới làm mặc định, rồi làm P4 (gửi activation nhanh hơn)."])
    pic(doc, "tung_buoc", 16.8, "Số chu kỳ cho một ảnh sau từng giai đoạn. Ba cột: model gốc, mức 50 %, mức 25 %")

    # ------------------------------------------------------------------------------------------------------------ 2
    sec(doc, "Đề xuất lần trước và tiến độ", 1, "tien_do")
    sec(doc, "Đề xuất nói gì", 2, "nhac_lai")
    para(doc, "OpenEye đã biết bỏ qua weight bằng 0 lúc nhân, nhưng chỉ ở đó. Khối weight gửi tới mỗi PE vẫn có độ dài cố định, "
              "nên model có nhiều số 0 vẫn phải nạp và gửi đủ như model không có số 0. Số đo ở đề xuất: 95 % weight bằng 0 mà cả mạng "
              "chỉ giảm 22,8 % chu kỳ, và phần nạp weight không giảm chu kỳ nào.")
    para(doc, "Đề xuất sửa điều này ở ba tầng. Model: đặt số 0 theo đúng cách phần cứng đọc weight. Toolchain: gửi khối ngắn đúng bằng "
              "phần có thật. Phần cứng: gửi dữ liệu của lượt sau trong lúc lượt trước đang tính.")
    sec(doc, "Thuật toán của đề xuất, tóm lược", 2, "thuat_toan")
    para(doc, "Ý chính: PE đọc weight theo từng cột 16 vị trí, nên muốn phần cứng nhanh hơn thì phải giới hạn số weight khác 0 trong từng cột, không phải trong cả "
              "layer. Khi mọi cột ngắn bằng nhau, mọi khối weight ngắn bằng nhau và 48 PE có cùng lượng việc. Thuật toán gồm sáu phần (⟦h:thuat_toan⟧).")
    pic(doc, "thuat_toan", 15.8, "Sáu phần của thuật toán trong đề xuất 17/12 và nơi chạy từng phần")
    para(doc, "Phần lõi là cách chọn weight giữ lại, áp cho 12 layer conv (trừ layer đầu):")
    nm.code(doc, [
        "với mỗi cột 16 weight (cùng kênh vào, cùng vị trí trong kernel):",
        "    giữ weight ở vị trí cuối của cột",
        "    giữ thêm 7 (mức 50 %) hoặc 3 (mức 25 %) weight có |w| lớn nhất còn lại",
        "    đặt các weight khác về 0",
        "điều kiện phải đúng ở mọi cột:",
        "    số weight khác 0 + (1 nếu vị trí cuối bằng 0) ≤ 8 (mức 50 %) hoặc 4 (mức 25 %)"])
    table(doc, ["Phần", "Nay ra sao", "Giải thích ở"], [
        ["1. Tìm cột", "đang dùng", "mục ⟦s:buoc_1⟧"],
        ["2. Chọn weight giữ lại", "đang dùng; |w| tính sau khi gộp chuẩn hoá (BatchNorm) vào weight, đúng giá trị phần cứng nhận", "mục ⟦s:buoc_3⟧"],
        ["3. Học tiếp", "đang dùng; ở mức 25 % weight đã đặt về 0 vẫn được cập nhật ngầm, nên có thể giành lại chỗ", "mục ⟦s:buoc_4⟧"],
        ["4. Đổi số nguyên và nén", "đường có sẵn của toolchain, không phải sửa", "mục ⟦s:buoc_5⟧"],
        ["5. Đặt độ dài khối", "đang là mặc định", "mục ⟦s:buoc_7⟧"],
        ["6. Gửi chồng lượt", "làm xong, mặc định tắt", "mục ⟦s:buoc_12⟧"],
        ["Đổi thứ tự filter cho bản dựng khác", "chưa làm, chưa cần", "mục ⟦s:buoc_5⟧"]], widths=[5.2, 8.9, 3.0])
    sec(doc, "Bản đồ 12 bước", 2, "ban_do")
    pic(doc, "ban_do", 15.8, "Mười hai bước của đề xuất và trạng thái ngày 25/12. Mục ⟦s:tung_buoc⟧ giải thích từng bước")
    table(doc, ["Giai đoạn", "Gồm các bước", "Kết quả chính", "Đã đưa lên GitHub"], [
        ["P0: model", "1–4, 6", f"độ chính xác {num(A[n50], 2)} % và {num(A[n25], 2)} %, không cột nào vượt giới hạn", "có"],
        ["P1: toolchain", "7–11", f"cả mạng {change(T[n50, 'on'], b0)} và {change(T[n25, 'on'], b0)}, không sửa RTL", "có, đang là mặc định"],
        ["P2 chặng 1: RTL", "12", f"thêm {change(T[n50, 'pa1'], T[n50, 'on'])} và {change(T[n25, 'pa1'], T[n25, 'on'])}", "chưa, mặc định tắt"],
        ["P2 chặng 2: RTL", "12", f"thêm {change(T[n50, 'pa2'], T[n50, 'pa1'])} và {change(T[n25, 'pa2'], T[n25, 'pa1'])}", "chưa, mặc định tắt"]],
        widths=[3.3, 2.8, 7.4, 3.6])
    pic(doc, "thoi_gian", 14.5, "Thời gian thực hiện, vẽ theo ngày commit và nhật ký chạy")
    sec(doc, "Các việc đã nêu ở báo cáo tuần trước (11/12)", 2, "tuan_truoc")
    table(doc, ["Việc đã nêu", "Nay ra sao"], [
        ["Chạy lại hồi quy đầy đủ sau khi đổi cách làm tròn", "Đã chạy trong P1 ngày 22/12: 289 đạt, 2 bỏ qua, 0 trượt"],
        ["Chồng phần gửi lượt sau lên lúc PE đang nhân", "Đã làm: đây là P2, mục ⟦s:buoc_12⟧"],
        ["Chọn chế độ mặc định cho model ít số 0", "Chưa quyết. Đề xuất này dùng chế độ nén cả activation và weight, hợp với model nhiều số 0"],
        ["Dùng model nhiều weight bằng 0", "Đã làm: đây chính là đề xuất 17/12, với vị trí số 0 đặt theo cột"],
        ["Nạp weight của layer sau trong lúc layer này tính", "Chưa làm; vẫn là một nhược điểm, mục ⟦s:nhuoc_diem⟧"]], widths=[7.4, 9.7])

    # ------------------------------------------------------------------------------------------------------------ 3
    sec(doc, "Kiến thức cần trước khi đọc tiếp", 1, "nen_tang")
    para(doc, "⟦h:he_thong⟧ là đường đi của dữ liệu. Một layer được chia thành nhiều lượt. Trong mỗi lượt, 48 PE nhận weight và "
              "activation, nhân rồi cộng, và trả tổng tạm về bộ đệm. Layer L3, layer dùng làm ví dụ trong báo cáo, có 512 lượt.")
    pic(doc, "he_thong", 15.0, "Đường đi của dữ liệu và bên trong một PE; các số ①–④ là bốn việc của một lượt")
    table(doc, ["Từ", "Nghĩa"], [
        ["PE", "phần tử tính; bản dựng gốc có 48 PE"],
        ["lượt", "một lần PE nhận dữ liệu, tính, rồi trả kết quả tạm"],
        ["cột", "các weight cùng nhân với một activation, mỗi weight thuộc một filter. Tối đa 16 weight, và mọi layer conv của VGG16-narrow đều dùng "
                "đủ 16 (mục ⟦s:buoc_1⟧). Mỗi PE giữ 12 cột trong một lượt"],
        ["word", "đơn vị 24 bit của bộ nhớ weight trong PE, chứa 2 weight khác 0. Cột đầy 16 giá trị cần 8 word. Khác với nhịp 64 bit của DMA (mục "
                 "⟦s:buoc_3⟧)"],
        ["khối weight", "toàn bộ weight một PE nhận trong một lượt: 12 cột × 8 word = 96 word khi không có số 0"],
        ["nạp", "đưa dữ liệu từ bộ nhớ ngoài vào bộ đệm trên chip qua DMA, mỗi layer một lần"],
        ["gửi", "đưa dữ liệu từ bộ đệm trên chip vào bộ nhớ nhỏ (SPad) trong từng PE, mỗi lượt một lần (mục ⟦s:buoc_12⟧)"],
        ["psum", "tổng tạm của phép nhân-cộng, trả về bộ đệm cuối mỗi lượt"],
        ["mức 50 %, mức 25 %", f"mỗi cột giữ tối đa 8 / 4 trong 16 weight. Tính cả mạng: {num(Z[n50])} % / {num(Z[n25])} % weight bằng 0, "
                               "vì layer đầu và layer cuối không áp quy tắc"]], widths=[3.6, 13.5])

    # ------------------------------------------------------------------------------------------------------------ 4
    sec(doc, "Giải thích từng bước của đề xuất", 1, "tung_buoc")
    para(doc, "Mỗi bước trả lời ba câu: vì sao cần, làm thế nào, đo được gì. Số thứ tự bước là số trong ⟦h:ban_do⟧.")

    sec(doc, "Bước 1 và 2: từ model gốc, tìm các filter nằm chung một cột", 2, "buoc_1")
    lead(doc, "Vì sao.", "PE lấy một activation rồi nhân với cả cột 16 weight. Muốn bớt việc cho PE thì phải bớt weight trong từng cột đó. "
                         "Đặt số 0 ở chỗ khác không làm cột ngắn đi.")
    lead(doc, "Vì sao mỗi cột có 16 filter.", "Con số này là sức chứa của một PE (⟦h:suc_chua⟧). Bộ nhớ weight của PE có 96 word, mỗi word chứa 2 weight, tức "
         "192 weight. Với kernel 3 × 3, mỗi lượt PE giữ 3 × 4 = 12 activation (3 theo chiều rộng kernel, 4 kênh vào), và mỗi activation cần một cột weight "
         "riêng. Vậy mỗi cột được 192 / 12 = 16 weight. Mỗi weight trong cột thuộc một filter, nên một cột ứng với 16 filter.")
    pic(doc, "suc_chua", 15.0, "Bộ nhớ weight của một PE và cách tính ra 16 filter mỗi cột")
    lead(doc, "Nếu layer có ít hơn hoặc nhiều hơn 16 filter.", "16 là mức tối đa, không phải số cố định. Layer ít filter thì cột ngắn lại, và số weight được giữ "
         "giảm theo cùng tỉ lệ. Layer nhiều filter thì được chia thành nhiều lượt, cột không dài thêm. Bảng dưới do chính toolchain tính.")
    shapes = {(r["filters"], r["kernel"], r["image"]): r for r in d["facts"]["shapes"]}
    kept = lambda n: f"{n // 2} / {n // 4}" if n % 8 == 0 else f"{n // 2} / không chia được"    # noqa: E731
    table(doc, ["Layer (kernel 3 × 3)", "Filter mỗi cột", "Số nhóm tính cùng lúc", "Số lượt", "Weight giữ lại mỗi cột (50 % / 25 %)"], [
        [f"{f} filter, ảnh {i} × {i}", str(r["M0"]), str(r["K"]), str(r["passes"]), kept(r["M0"])]
        for (f, i) in ((8, 16), (24, 16), (32, 16), (64, 16), (32, 4), (64, 4)) for r in (shapes[f, 3, i],)],
        widths=[4.6, 2.6, 3.2, 2.0, 4.7], align_right=(1, 2, 3))
    bullets(doc, [
        "Filter mỗi cột × số nhóm × số lượt = số filter của layer.",
        "Số weight giữ lại phải là số chẵn vì mỗi word chứa 2 weight. Cột 12 vì vậy không dùng được mức 25 % (ra 3 weight).",
        "Cột ngắn kém hiệu quả hơn: mỗi lượt vẫn mất 72 chu kỳ gửi activation mà tính được ít filter hơn.",
        f"Kernel khác thì số cột khác (5 × 5: {shapes[32, 5, 16]['columns']} cột, 1 × 1: {shapes[32, 1, 16]['columns']} cột), nhưng toolchain vẫn đặt trần 16. "
        "Trần này khớp với cách nén: ô đếm số 0 chỉ có 4 bit, đếm được tối đa 15 số 0 liền nhau. Muốn cột dài hơn 16 phải sửa toolchain."])
    lead(doc, "Làm thế nào: vì sao cách chia phụ thuộc kích thước ảnh.", "Model gốc là VGG16-narrow đã huấn luyện trên CIFAR-10. Với kernel 3 × 3, 48 PE làm việc như một "
         "bảng 3 hàng × 16 cột (⟦h:vung_pe⟧). Ba hàng ứng với ba hàng của kernel; mỗi cột PE tính một vị trí theo chiều ngang của ảnh ra. Ảnh rộng 16 dùng hết 16 cột PE, nên mỗi lượt chỉ tính "
         "được một nhóm 16 filter; ảnh rộng 32 cũng vậy, mỗi hàng ảnh chia làm hai lượt. Ảnh rộng 8 chỉ cần 8 cột PE, nên nửa còn lại tính nhóm thứ hai. Ảnh rộng 4 hoặc 2 đủ chỗ cho bốn nhóm.")
    pic(doc, "vung_pe", 15.0, "Số nhóm filter tính cùng lúc theo bề rộng ảnh ra, và các filter của từng nhóm ở lượt đầu")
    lead(doc, "Filter nào vào nhóm nào.", "Toolchain chia filter lần lượt cho các nhóm, giống chia bài: có 4 nhóm (đánh số 0 đến 3) thì filter 0 vào nhóm 0, filter 1 vào nhóm 1, …, filter 4 lại vào nhóm 0. "
         "Một cột vì vậy gồm các filter cách nhau K (⟦h:nhom_cot⟧). Công thức, với W là bề rộng ảnh ra:")
    nm.code(doc, [
        "K = 16 / (4 · ⌈W / 4⌉), lấy phần nguyên      (W từ 9 trở lên: K = 1)",
        "f = p · 16 · K + j · K + o",
        "    f: số thứ tự filter    p: lượt    o: nhóm (0 … K−1)    j: vị trí trong cột (0 … 15)",
        "ngược lại:  p = f div (16 · K);  r = f mod (16 · K);  j = r div K;  o = r mod K",
        "    div: phần nguyên của phép chia    mod: phần dư"])
    column = lambda f, k: [f // (16 * k) * 16 * k + j * k + f % k for j in range(16)]    # noqa: E731
    span = lambda c: f"{c[0]}, {c[1]}, {c[2]}, …, {c[-1]}"                              # noqa: E731
    table(doc, ["Ví dụ filter 21", "K", "Lượt p", "Vị trí j", "Nhóm o", "Các filter chung cột với nó"], [
        [name, str(k), str(21 // (16 * k)), str(21 % (16 * k) // k), str(21 % k), span(column(21, k))]
        for name, k in (("ảnh rộng 16 hoặc 32", 1), ("ảnh rộng 8", 2), ("ảnh rộng 4 hoặc 2", 4))],
        widths=[4.4, 1.3, 1.8, 2.0, 2.0, 5.6], align_right=(1, 2, 3, 4))
    para(doc, "Công cụ tools/nm0_geometry.py không tự đoán K. Nó dựng từng layer bằng chính toolchain, đọc ra K và số filter mỗi cột, rồi ghi vào một file để bước huấn luyện dùng "
              "công thức trên. Huấn luyện và phần cứng nhờ vậy luôn hiểu cột giống nhau.")
    pic(doc, "nhom_cot", 14.5, "Các filter nằm chung một cột: layer ảnh lớn và layer ảnh nhỏ chia khác nhau (layer 8 × 8 xen kẽ theo 2)")
    lead(doc, "Kết quả.", "Công thức khớp với cách toolchain thật sự xếp weight, so từng weight một ở cả 13 layer conv (21 test).")

    sec(doc, "Bước 3: chọn weight được giữ trong mỗi cột", 2, "buoc_3")
    lead(doc, "Vì sao.", "Mỗi word chứa 2 weight khác 0. Cột còn 8 weight thì vừa 4 word, còn 4 weight thì vừa 2 word, tức ngắn đúng một nửa hoặc "
                         "một phần tư.")
    lead(doc, "Vì sao mỗi word chỉ có 2 weight.", "Có hai loại đơn vị khác nhau (⟦h:word⟧). Đường DMA từ bộ nhớ ngoài vào chip rộng 64 bit. Còn word của bộ nhớ "
         "weight trong PE rộng 24 bit, gồm 2 ô; mỗi ô có 8 bit giá trị và 4 bit đếm số 0 đứng trước. Word của PE chỉ cần 2 weight vì mỗi PE có 2 bộ nhân, mỗi chu "
         "kỳ dùng đúng 2 weight. Khi đi qua DMA, các word 24 bit được ghép nối tiếp nhau.")
    pic(doc, "word", 15.0, "Word 24 bit trong PE và cách ghép vào đường DMA 64 bit")
    lead(doc, "Làm thế nào.", "Giữ vị trí cuối cột và các weight có độ lớn cao nhất (7 ở mức 50 %, 3 ở mức 25 %), đặt phần còn lại về 0 "
                              "(⟦h:quy_tac⟧).")
    pic(doc, "quy_tac", 15.0, "Một cột 16 weight ở ba mức. Giá trị là ví dụ minh hoạ, số word tính bằng bộ mã hoá thật của dự án")
    lead(doc, "Vì sao luôn giữ weight ở vị trí cuối.", "Dữ liệu gửi tới PE không có dấu hiệu “hết cột”. PE phải tự đếm: mỗi ô phủ các số 0 đứng trước nó cộng chính nó, và khi cộng dồn đủ 16 vị "
         "trí thì cột kết thúc. Lúc đó PE ghi lại cột dừng ở word nào, để sau này tìm được cột cần đọc.")
    pic(doc, "cuoi_cot", 15.0, "Cách PE đếm tới cuối cột, cùng ví dụ như hình trước. Các ô do bộ mã hoá thật của dự án sinh ra")
    bullets(doc, [
        "Nếu weight cuối bằng 0, phép đếm dừng trước 16. Toolchain phải thêm một ô kết thúc có giá trị 0 để đếm cho đủ (ô cam trong ⟦h:cuoi_cot⟧).",
        "Ô kết thúc chiếm chỗ đúng bằng một weight thật. Cùng 4 word, giữ vị trí cuối thì chứa được 8 weight thật, bỏ thì chỉ được 7. Muốn đủ 8 weight mà bỏ vị trí cuối thì cần 5 word.",
        "Đây không phải điều kiện để tính đúng: weight cuối bằng 0 thì kết quả vẫn đúng, chỉ phí một ô. Vì vậy điều kiện của cột có thêm phần “+ 1 nếu vị trí cuối bằng 0”.",
        "Hệ quả: filter đứng cuối mỗi nhóm (1 trong 16 filter) không bị đặt weight nào về 0."])
    lead(doc, "Kết quả.", "Không cột nào vượt giới hạn, kể cả sau khi đổi sang số nguyên 8 bit (bước 6).")

    sec(doc, "Bước 4: cho model học tiếp để lấy lại độ chính xác", 2, "buoc_4")
    lead(doc, "Vì sao.", f"Đặt đột ngột nhiều weight về 0 làm model nhận sai nhiều: còn {num(A['nm50_os'], 2)} % ở mức 50 %, và {num(A['nm25_os'], 2)} % "
                         "(bằng đoán bừa) ở mức 25 %.")
    lead(doc, "Làm thế nào.", "Cho model học thêm trên tập ảnh huấn luyện để các weight còn lại bù cho phần đã mất. Mỗi vòng (epoch) là một lần xem hết "
                              "50.000 ảnh. Mức 50 % học 3 vòng, vị trí số 0 giữ nguyên. Mức 25 % học 12 vòng: 10 vòng đầu vị trí số 0 được phép thay đổi, miễn mỗi "
                              "cột vẫn đúng giới hạn, và 2 vòng cuối giữ cố định. Model gốc đã học 40 vòng.")
    pic(doc, "hoc_tiep", 13.5, "Độ chính xác ngay sau khi đặt số 0 và sau khi học tiếp")
    pic(doc, "qua_vong", 14.0, "Độ chính xác sau từng vòng học tiếp, đo trước khi đổi sang số nguyên 8 bit")
    lead(doc, "Vì sao bỏ một nửa weight mà vẫn gần bằng ban đầu.", "Các con số là đo; cách giải thích là cách hiểu thông thường, chưa có phép thử riêng.")
    bullets(doc, [
        f"Weight bị bỏ là weight nhỏ. Mức 50 % bỏ một nửa số weight nhưng vẫn giữ {num(d['kept'][0.5])} % tổng độ lớn. Mức 25 % chỉ còn {num(d['kept'][0.25])} %, "
        "nên khó hồi phục hơn.",
        f"Model không học lại từ đầu. Độ chính xác tụt xuống {num(A['nm50_os'], 0)} % vì 12 layer cùng bị lệch một lúc; các weight còn lại chỉ cần chỉnh nhẹ, nên chỉ sau "
        f"một vòng đã về {num(d['epochs'][n50][0], 2)} %.",
        "Model có dư weight: khoảng 408.000 tham số cho bài toán phân 10 lớp, nên nhiều weight có vai trò trùng nhau.",
        f"Khả năng này có giới hạn: mức 25 % học lâu gấp bốn mà vẫn kém model gốc {num(A['base'] - A[n25], 2)} điểm."])
    lead(doc, "Kết quả.", f"{num(Z[n50])} % weight bằng 0 → đúng {num(A[n50], 2)} % ({num(A[n50] - A['base'], 2)} điểm, nằm trong sai số của phép đo). "
                          f"{num(Z[n25])} % weight bằng 0 → đúng {num(A[n25], 2)} % ({num(A[n25] - A['base'], 2)} điểm, là giảm thật).")

    sec(doc, "Bước 5 và 6: đưa model sang toolchain", 2, "buoc_5")
    para(doc, "Bước 5 (chưa làm) đổi thứ tự filter khi muốn chạy cùng model trên bản dựng có số PE khác, vì khi đó các filter chung cột sẽ khác. "
              "Hiện chỉ dùng một bản dựng nên chưa cần. Bước 6 dùng đường có sẵn: xuất model, rồi đổi weight sang số nguyên 8 bit. Bước này có thể "
              "làm vài weight rất nhỏ thành 0, nhưng không bao giờ làm cột dài thêm.")

    sec(doc, "Bước 7 và 8: gửi khối weight ngắn lại (P1)", 2, "buoc_7")
    lead(doc, "Vì sao.", "Mọi PE của một layer dùng chung một độ dài khối. Trước đây độ dài này luôn là 96 word, nên phần trống sau khi nén vẫn bị gửi.")
    lead(doc, "Vì sao cách cũ luôn gửi 96 word.", "Phần cứng chỉ nhận một con số độ dài cho cả layer, rồi gửi đúng số word đó cho mọi PE ở mọi lượt. Toolchain cũ tính con số "
         "này từ kích thước layer, 12 cột × 8 word = 96, mà không nhìn vào giá trị weight. Cách đó luôn đủ chỗ cho mọi trường hợp, nhưng PE chỉ cần 48 word vẫn phải nhận thêm "
         "48 word đệm không có weight nào.")
    lead(doc, "Làm thế nào.", "Toolchain mã hoá weight trước, tìm khối dài nhất trong layer, rồi dùng đúng độ dài đó cho mọi PE (⟦h:khoi_weight⟧, trái). "
                              "RTL không phải sửa.")
    pic(doc, "khoi_weight", 15.5, "Trái: khối gửi cho bốn PE ở mức 50 %, trước và sau. Phải: độ dài khối đo được ở 12 layer conv áp quy tắc")
    lead(doc, "Khối dài nhất là gì, khi mỗi cột đã chỉ còn 8 hoặc 4 weight.", "Đây là hai việc nối tiếp nhau. Lúc huấn luyện, quy tắc cột giữ 8 hoặc 4 weight mỗi cột. Lúc xuất ra "
         "phần cứng, toolchain không biết model có theo quy tắc hay không, nên nó nén weight của từng PE, đếm số word và lấy số lớn nhất. Với model theo quy tắc, mọi khối dài bằng "
         "nhau nên số lớn nhất chính là 12 × 4 = 48 hoặc 12 × 2 = 24 word (⟦h:khoi_tung_pe⟧). Với model có số 0 ở vị trí tự do, các khối dài ngắn khác nhau và mọi PE phải "
         "theo khối dài nhất.")
    pic(doc, "khoi_tung_pe", 16.0, "Số word thật sự cần của từng khối weight ở layer L3, so với số word phải gửi")
    lead(doc, "Kết quả.", "Khối còn đúng 48 và 24 word ở 12 layer áp quy tắc; layer đầu không áp quy tắc nên vẫn 96. Model có 80 % weight bằng 0 ở vị trí tự do vẫn phải "
                          "gửi 35 đến 45 word, dài hơn mức 25 % dù nhiều số 0 hơn: ở L3 các khối trung bình chỉ cần 27 word, nhưng một khối cần 42 nên mọi PE phải nhận 42. Đây "
                          "là lý do cần quy tắc cột chứ không chỉ cần nhiều số 0.")

    sec(doc, "Bước 9 đến 11: phần cứng được lợi gì từ khối ngắn", 2, "buoc_9")
    para(doc, "Khối ngắn giúp ở ba chỗ. Bước 9: nạp weight từ bộ nhớ ngoài ít word hơn. Bước 10: gửi weight tới PE mỗi lượt nhanh hơn. "
              "Bước 11: PE đọc ít word hơn cho mỗi activation, nên phần nhân cũng ngắn lại.")
    bullets(doc, [
        f"Nạp weight qua DMA: {fmt(phase('base', 'on', 'load_wght'))} → {both(lambda m: fmt(phase(m, 'on', 'load_wght')))} chu kỳ "
        f"({both(lambda m: change(phase(m, 'on', 'load_wght'), phase('base', 'on', 'load_wght'), 0))}).",
        "Gửi weight mỗi lượt: 98 → 50 / 26 chu kỳ (96 / 48 / 24 word, cộng 2 chu kỳ của giao thức gửi).",
        f"Một lượt L3: 196,5 → {both(lambda m: num(step[m, 'on', 3]))} chu kỳ.",
        f"Cả mạng: {both(lambda m: change(T[m, 'on'], b0))}.",
        ])
    pic(doc, "luot_p1", 13.0, "Một lượt của layer L3 trên mạch cũ, trước và sau khi khối weight ngắn lại")
    para(doc, "⟦h:luot_p1⟧ cũng cho thấy phần còn lãng phí: khi PE nhân thì đường gửi đứng yên, và khi gửi thì bộ nhân đứng yên. Bước 12 xử lý chỗ này.")

    sec(doc, "Bước 12: chồng lượt sau lên lượt trước (P2, sửa RTL)", 2, "buoc_12")
    lead(doc, "Vì sao.", "Mỗi PE chỉ có một ngăn nhớ cho activation và một ngăn cho weight. PE đang đọc ngăn đó để tính thì không thể ghi dữ liệu mới vào, "
                         "nên việc gửi phải chờ.")
    wght_l3 = lambda m: next(x for x in d["run"][m, "pa2"]["layers"] if x["index"] == 3)["phases"]["load_wght"]["cycles"]    # noqa: E731
    lead(doc, "“Gửi” là gửi từ đâu tới đâu.", "Dữ liệu đi qua ba đoạn đường (⟦h:ba_duong⟧). “Gửi” trong báo cáo là đoạn ②: từ bộ đệm chung trên chip vào bộ nhớ nhỏ (SPad) trong từng PE.")
    pic(doc, "ba_duong", 15.0, "Ba đoạn đường của dữ liệu; chỉ đoạn ② và ③ chạy cùng lúc")
    bullets(doc, [
        f"① Nạp qua DMA: mỗi layer một lần, xong rồi pha tính mới bắt đầu. Riêng weight của L3 mất {fmt(wght_l3(n50))} / {fmt(wght_l3(n25))} chu kỳ (mức 50 % / 25 %). Activation chỉ đi qua DMA ở layer "
        "đầu; các layer sau dùng kết quả của layer trước, đã nằm sẵn trong bộ đệm.",
        "② Gửi: mỗi lượt một lần, 48 / 24 word weight và 72 chu kỳ activation.",
        "③ Đọc và nhân: ngay trong PE, từ SPad ra bộ nhân.",
        "Đoạn ② và ③ dùng đường dây khác nhau, chỉ gặp nhau ở SPad. Khi SPad có hai ngăn thì chúng không còn vướng nhau. Đoạn ① chưa chồng với phần tính (mục ⟦s:nhuoc_diem⟧). Toolchain chỉ chuẩn bị "
        "dữ liệu trên máy tính từ trước, không tham gia lúc chip chạy."])
    lead(doc, "Làm thế nào, phần 1: hai ngăn nhớ.", "Hai ngăn nằm trong từng PE, ở cả SPad activation và SPad weight; bộ đệm chung không đổi. PE đọc một ngăn trong lúc đường gửi ghi vào ngăn kia; "
                                                    "đầu lượt sau hai ngăn đổi vai (⟦h:hai_ngan⟧).")
    pic(doc, "hai_ngan", 14.5, "Hai ngăn nhớ trong PE")
    lead(doc, "Hai ngăn có đủ cho 2 bộ nhân không.", "Đủ, vì hai con số này không liên quan nhau. Hai bộ nhân cùng dùng một activation và một word (2 weight của 2 filter) đọc từ cùng một ngăn, nên mỗi chu kỳ "
         "chỉ cần đọc một lần. Số ngăn là số lượt PE giữ cùng lúc: một lượt đang tính, một lượt đang nhận. Thêm ngăn thứ ba cũng không làm lượt ngắn hơn, vì cái chặn hiện nay là 72 chu kỳ gửi "
         "activation, không phải thiếu chỗ chứa.")
    lead(doc, "Vì sao không dùng queue.", "Queue chỉ lấy ra theo thứ tự, còn PE cần đọc weight nhảy cóc: activation bằng 0 thì bỏ qua cả cột weight của nó (⟦h:ngan_queue⟧).")
    pic(doc, "ngan_queue", 14.5, "Đọc weight bằng hai ngăn và bằng queue, cùng một lượt (minh hoạ)")
    bullets(doc, [
        f"Với queue, word của cột bị bỏ qua vẫn phải lấy ra rồi vứt đi, nên lượt nào cũng mất đủ 48 / 24 chu kỳ đọc weight (mức 50 % / 25 %). Đo trên mạch hiện nay, PE chậm nhất trung bình chỉ mất "
        f"{both(lambda m: num(d['mac_pass'][m, 3], 0))} chu kỳ ở L3 và {both(lambda m: num(d['mac_pass'][m, 11], 0))} ở L11.",
        "Phần phí đó hiện chưa làm lượt dài thêm, vì lượt còn bị chặn bởi việc gửi activation. Nó sẽ lộ ra khi P4 gỡ giới hạn này.",
        "Layer đủ nhỏ chỉ gửi weight một lần rồi dùng cho nhiều lượt (không gặp ở các conv của VGG16-narrow). Dữ liệu trong queue lấy ra là mất, còn trong ngăn thì đọc lại được.",
        "Queue không tiết kiệm bộ nhớ: nó vẫn phải chứa đủ weight của lượt đang tính và lượt sau.",
        "Activation được đọc đúng thứ tự nên queue cũng làm được. Dự án dùng hai ngăn cho cả hai để chỉ có một cách đổi lượt, và để giữ nguyên bộ ghi và bộ nhân. Đây là lý do thiết kế; phương án queue chưa được "
        "dựng để đo."])
    lead(doc, "Làm thế nào, phần 2: bộ điều phối lượt.", "Khi việc gửi chồng lên việc tính, phải có một chỗ quyết định lúc nào lượt mới được bắt đầu. Khối mới "
         "hdl/pass_sequencer.v giữ ba cờ và chỉ phát lệnh khi cả ba đã đủ (⟦h:dieu_phoi⟧).")
    pic(doc, "dieu_phoi", 14.0, "Bộ điều phối lượt. Hai chặng khác nhau ở cờ thứ ba")
    para(doc, "Công việc chia làm hai chặng để đo riêng từng phần. Chặng 1 gửi chồng activation. Chặng 2 gửi chồng cả weight, và cho lượt sau bắt đầu ngay khi mọi "
              "PE đã trả psum, không chờ psum đi hết đường về bộ đệm (sớm hơn 25 chu kỳ).")
    pic(doc, "luot_p2", 15.0, "Bốn dòng thời gian đo được của layer L3: việc gửi (xanh, cam) dần nằm chồng lên việc nhân (lục)")
    lead(doc, "Kết quả.", f"Mức 50 %: một lượt {num(step[n50, 'on', 3])} → {num(step[n50, 'pa1', 3])} → {num(step[n50, 'pa2', 3])} chu kỳ. Mức 25 %: "
                          f"{num(step[n25, 'on', 3])} → {num(step[n25, 'pa1', 3])} → {num(step[n25, 'pa2', 3])}. Lượt nay chỉ còn dài bằng 72 chu kỳ gửi "
                          "activation cộng 11 chu kỳ khởi động.")
    lead(doc, "Phần bỏ.", "Đề xuất còn nêu việc giữ weight trong PE để khỏi gửi lại. Nay weight được gửi song song và không làm lượt dài thêm ở hai mức này, nên "
                          "phần đó không còn mang lợi ở bản dựng hiện tại.")

    # ------------------------------------------------------------------------------------------------------------ 5
    sec(doc, "Kết quả hiện tại", 1, "ket_qua")
    para(doc, "Mọi số chu kỳ dưới đây đo bằng mô phỏng RTL trên một ảnh. Ảnh thứ hai cho số chu kỳ lệch không quá 0,2 %.")
    sec(doc, "Cả mạng, theo từng pha", 2, "ca_mang")
    para(doc, "Mỗi model được đo ở bốn cấu hình. Cả phần 5 gọi chúng bằng tên trong bảng. “Khối ngắn” là khối weight đã rút còn 48 hoặc 24 word; model gốc không rút được nên vẫn là 96. “Gửi chồng” là gửi dữ liệu của lượt sau ngay trong lúc PE còn tính lượt này.")
    table(doc, ["Cấu hình", "Word mỗi khối (gốc / 50 % / 25 %)", "Ngăn nhớ trong PE (activation / weight)", "Lượt sau bắt đầu khi", "Tên ở mục khác"], [
        ["Khối 96 word, không gửi chồng", "96 / 96 / 96", "1 / 1", "dữ liệu gửi xong (chỉ gửi sau khi PE tính xong)", "mạch và toolchain cũ"],
        ["Khối ngắn, không gửi chồng", "96 / 48 / 24", "1 / 1", "như trên", "P1"],
        ["Khối ngắn, gửi chồng activation", "96 / 48 / 24", "2 / 1", "dữ liệu gửi xong và psum lượt trước đã về bộ đệm", "P2 chặng 1"],
        ["Khối ngắn, gửi chồng activation và weight", "96 / 48 / 24", "2 / 2", "dữ liệu gửi xong và mọi PE đã trả psum", "P2 chặng 2"]],
        widths=[4.3, 3.1, 3.1, 4.2, 2.4])
    para(doc, "Phần giống nhau: VGG16-narrow, cùng một ảnh CIFAR-10, 48 PE, mỗi PE 2 bộ nhân, DMA 64 bit, nén cả weight và activation. Layer đầu không áp quy tắc nên khối luôn là 96 word. "
              "Tham số khi chạy: PASS_OVERLAP lần lượt là 0, 0, 1, 2; riêng dòng đầu đặt thêm OPENEYE_WGHT_BLOCK = dense.")
    pic(doc, "theo_pha", 16.5, "Chu kỳ của cả mạng chia theo pha. Ba cột bên trái là cấu hình của từng lần đo. Hai cấu hình giữa của model gốc không vẽ vì gần như không đổi so với cấu hình đầu")
    table(doc, ["", "Model gốc", "Mức 50 %", "Mức 25 %"], [
        ["Weight bằng 0"] + [f"{num(Z[m])} %" for m in fig.MODELS],
        ["Độ chính xác (10.000 ảnh)"] + [f"{num(A[m], 2)} %" for m in fig.MODELS],
        ["Khối 96 word, không gửi chồng"] + [fmt(T[m, "off"]) for m in fig.MODELS],
        ["Khối ngắn, không gửi chồng"] + [fmt(T[m, "on"]) for m in fig.MODELS],
        ["Khối ngắn, gửi chồng activation"] + [fmt(T[m, "pa1"]) for m in fig.MODELS],
        ["Khối ngắn, gửi chồng activation và weight"] + [fmt(T[m, "pa2"]) for m in fig.MODELS],
        ["Cấu hình cuối so với model gốc ở cấu hình đầu"] + [change(T[m, "pa2"], b0) for m in fig.MODELS],
        ["Cấu hình cuối so với model gốc cùng cấu hình"] + ["—"] + [change(T[m, "pa2"], T["base", "pa2"]) for m in (n50, n25)]],
        widths=[7.5, 3.2, 3.2, 3.2], align_right=(1, 2, 3))
    bullets(doc, [
        "Khối weight ngắn giảm cả phần nạp weight lẫn pha tính. Gửi chồng chỉ giảm pha tính; các pha khác không đổi chu kỳ nào.",
        "Gửi chồng cả weight giúp cả model gốc (−27,1 %), vì 98 chu kỳ gửi weight mỗi lượt nay chạy song song với phần nhân. Chỉ gửi chồng activation thì không giúp model gốc: "
        "khi đó lượt vẫn phải chờ gửi weight, lâu hơn gửi activation.",
        "MNIST đã huấn luyện (không ép số 0) cũng nhanh hơn 23,5 đến 23,8 % khi gửi chồng cả activation và weight."])
    sec(doc, "Từng layer", 2, "tung_layer")
    pic(doc, "theo_layer", 15.5, "Độ dài trung bình một lượt ở 13 layer conv. Trong ngoặc: số ngăn nhớ activation / weight")
    para(doc, "Khi gửi chồng cả activation và weight, mọi layer conv trừ layer đầu đều ở 83,0 chu kỳ mỗi lượt, ở cả hai mức. Layer đầu (L0) không áp quy tắc nên còn khoảng 107 chu kỳ.")
    sec(doc, "Độ chính xác và tốc độ", 2, "danh_doi")
    pic(doc, "danh_doi", 14.5, "Độ chính xác và số chu kỳ: mũi tên đi từ không gửi chồng tới gửi chồng cả hai")
    sec(doc, "Tài nguyên và tần số trên FPGA", 2, "vivado")
    pic(doc, "vivado", 15.5, "Kết quả Vivado sau đi dây trên chip ZU7EV, chu kỳ clock 4 ns (250 MHz). Dưới mỗi cột là số ngăn nhớ activation / weight; cột 1 / 1 là bản dựng ngày 07/12")
    para(doc, "Hai ngăn nhớ không tốn thêm khối BRAM nào, vì bộ nhớ weight trong mỗi PE trước đây mới dùng một phần của khối. LUT và FF hơi giảm so với bản không gửi chồng. "
              "Thiết kế vẫn đạt 250 MHz, nhưng khi gửi chồng cả activation và weight, độ dư từ 0,152 còn 0,107 ns.")
    sec(doc, "Kiểm chứng", 2, "kiem_chung")
    table(doc, ["Phép kiểm", "Kết quả khi gửi chồng activation và weight (2 / 2 ngăn)"], [
        ["Cả mạng VGG16-narrow, 3 model × 2 ảnh", "6 / 6 đúng từng bit"],
        ["Từng layer chạy riêng", "31 / 31 đạt"],
        ["Hồi quy đầy đủ", "306 đạt, 2 bỏ qua, 0 trượt"],
        ["Hồi quy với một nửa weight bằng 0", "289 đạt, 2 bỏ qua, 0 trượt"],
        ["Tắt gửi chồng (PASS_OVERLAP = 0)", "289 đạt, 2 bỏ qua, 0 trượt; số chu kỳ giống hệt trước khi sửa RTL"],
        ["Test Python và test khối RTL", "957 + 188 đạt"],
        ["Cố ý cấy lỗi vào mạch để thử bộ test", "test khối bắt 19 / 19; test cả hệ thống bắt 5 / 8, ba lỗi lọt vẫn cho kết quả đúng"]], widths=[7.6, 9.5])
    para(doc, "Hai test bị bỏ qua là hai test cả mạng VGG16-narrow, đã chạy riêng ở dòng đầu.")

    # ------------------------------------------------------------------------------------------------------------ 6
    sec(doc, "Đánh giá đề xuất", 1, "danh_gia")
    sec(doc, "Ước lượng có đúng không", 2, "uoc_luong")
    pic(doc, "uoc_luong", 15.5, "Ước lượng so với số đo. Trái: ước lượng của đề xuất cho hai ngăn activation bị sai và đã sửa. Phải: cả mạng")
    para(doc, "Cả mạng, ước lượng lệch số đo không quá 1,1 % (P1: ước lượng của đề xuất; P2: mô hình của bản thiết kế 23/12). Chỗ sai là độ dài một lượt khi có hai ngăn "
              "activation. Ở mức 25 % đề xuất ghi 72 chu kỳ, vì quên rằng lượt sau còn phải chờ kết quả tạm của lượt trước. Bản thiết kế phát lại 7.710 lượt đã đo, sửa con số "
              "thành 84,6, rồi thêm phần bắt đầu sớm ở chặng 2 để gỡ chỗ chờ đó.")
    sec(doc, "Từng điều đề xuất đã hứa", 2, "tung_dieu")
    table(doc, ["Đề xuất nói", "Đo được", "Đánh giá"], [
        ["Khối weight còn 50 % / 25 %", "48 / 24 trên 96 word ở 12 layer conv", "Đúng"],
        ["P1 làm cả mạng nhanh hơn khoảng 31 % / 42 %", f"{both(lambda m: change(T[m, 'on'], b0))}", "Đúng"],
        ["P1 không cần sửa RTL", "RTL cũ đúng từng bit với khối ngắn", "Đúng"],
        ["Độ chính xác lấy lại được ở 50 %", f"{num(A[n50], 2)} so với {num(A['base'], 2)} %", "Đúng"],
        ["Mức 25 % cần học kỹ hơn, độ chính xác chưa biết", f"{num(A[n25], 2)} %, đạt ngưỡng đã đặt (89,17 %)", "Dùng được, mất 0,91 điểm"],
        ["Hai ngăn activation: 113 / 72 chu kỳ mỗi lượt", f"{both(lambda m: num(step[m, 'pa1', 3]))}", "Sai ở cả hai mức, đã sửa ở thiết kế"],
        ["Giữ weight trong PE để nhanh hơn nữa", "Không cần sau P2 chặng 2", "Bỏ"]], widths=[6.6, 6.2, 4.3])
    sec(doc, "Nhận xét chung", 2, "nhan_xet")
    bullets(doc, [
        f"Quy tắc cột hơn hẳn cách đặt số 0 tự do. Cùng mạch cũ và khối ngắn, model {num(Z['w80_ft'], 0)} % weight bằng 0 ở vị trí tự do cần {fmt(T['w80_ft', 'on'])} chu "
        f"kỳ và đúng {num(A['w80_ft'], 2)} %. Mức 25 % có ít số 0 hơn ({num(Z[n25])} %) mà nhanh hơn ({fmt(T[n25, 'on'])}) và đúng hơn ({num(A[n25], 2)} %).",
        f"Phần lợi riêng của quy tắc nhỏ lại khi mạch tốt lên. Trên mạch cũ nó giảm {both(lambda m: num(100 * (1 - T[m, 'on'] / b0)))} %; trên mạch mới còn "
        f"{both(lambda m: num(100 * (1 - T[m, 'pa2'] / T['base', 'pa2'])))} %, vì mạch mới giúp cả model gốc.",
        f"Mốc so sánh là model gốc trên cùng bản dựng. Với model gốc, bản dựng không nén weight nhanh hơn một chút: {fmt(dense10)} chu kỳ trên mạch cũ (chưa đo "
        f"trên mạch mới). So với mốc này, mức 50 % giảm {num(100 * (1 - T[n50, 'pa2'] / dense10))} % và mức 25 % giảm {num(100 * (1 - T[n25, 'pa2'] / dense10))} %.",
        f"Hiện nay mức 50 % là lựa chọn hợp lý hơn: gần như không mất độ chính xác, và chỉ nhiều hơn {num(100 * (T[n50, 'pa2'] / T[n25, 'pa2'] - 1))} % chu kỳ so với mức 25 %. "
        "Mức 25 % đáng dùng hơn khi P4 gỡ được giới hạn gửi activation.",
        "Kết luận: đề xuất đáng tiếp tục. Phần không sửa RTL đã mang lại hơn một nửa mức giảm, phần sửa RTL không tốn thêm tài nguyên."])

    # ------------------------------------------------------------------------------------------------------------ 7
    sec(doc, "Nhược điểm hiện tại", 1, "nhuoc_diem")
    pic(doc, "con_lai", 16.0, "Thời gian của một ảnh sau P2 chặng 2 đi đâu. Bộ nhân được tính là làm việc khi ít nhất một PE đang nhân")
    table(doc, ["Nhược điểm", "Ảnh hưởng", "Hướng xử lý"], [
        ["Gửi activation mất 72 chu kỳ mỗi lượt", f"Bộ nhân chờ {num(100 - d['mac_share'][n50, 'pa2'], 0)} % / {num(100 - d['mac_share'][n25, 'pa2'], 0)} % pha tính; hai mức có pha tính bằng nhau", "P4"],
        ["Nạp weight và chuyển activation vẫn chạy trước pha tính", f"{num(100 * (phase(n50, 'pa2', 'load_wght') + phase(n50, 'pa2', 'convert_iact')) / T[n50, 'pa2'], 0)} % / "
         f"{num(100 * (phase(n25, 'pa2', 'load_wght') + phase(n25, 'pa2', 'convert_iact')) / T[n25, 'pa2'], 0)} % thời gian của một ảnh", "Nạp trước cho layer sau (chưa có trong kế hoạch)"],
        ["Mức 25 % mất độ chính xác", f"Kém model gốc {num(A['base'] - A[n25], 2)} điểm, kém mức 50 % là {num(A[n50] - A[n25], 2)} điểm; so với mức 50 % chu kỳ chỉ giảm "
         f"{num(100 * (1 - T[n25, 'pa2'] / T[n50, 'pa2']))} %", "Dùng mức 50 % cho tới khi có P4"],
        ["Quy tắc gắn với bản dựng", "Đổi số PE thì các filter chung cột đổi theo, khối weight dài lại", "P0c"],
        ["Layer đầu, layer Dense và kernel lớn chưa được lợi hết", "Layer đầu và Dense không áp quy tắc; Dense giữ đường cũ; kernel 5 × 5 chưa bắt đầu sớm", "Ảnh hưởng nhỏ ở VGG16-narrow"],
        ["Độ dư timing ít", "0,107 ns ở chu kỳ 4 ns", "Kiểm lại Vivado sau mỗi lần sửa RTL"],
        ["Phạm vi đo còn hẹp", "Một mạng chính, một bộ ảnh, chu kỳ đo trên 2 ảnh, chưa chạy trên board thật", "Thử thêm mạng và board"],
        ["Còn lỗi mở", "#58: pooling có thể mất dữ liệu khi DMA chờ theo tín hiệu ready. #59 (mới): kernel chẵn 4 × 4, 6 × 6 cho kết quả sai mà toolchain không báo", "Cả hai không ảnh hưởng số đo trong "
         "báo cáo; #58 phải sửa trước khi lên board"]], widths=[4.6, 7.9, 4.6])

    # ------------------------------------------------------------------------------------------------------------ 8
    sec(doc, "Các bước tiếp theo trong kế hoạch", 1, "tiep_theo")
    para(doc, "Kế hoạch: doc/experiments/2026-12-17_nm0_proposal/plan.md, mục 8.")
    pic(doc, "lo_trinh", 14.5, "Lộ trình trong plan.md và trạng thái ngày 25/12")
    lead(doc, "1. Khép lại P2.", "Quyết định có bật mạch chặng 2 làm mặc định không, rồi đưa mã nguồn lên GitHub. Nếu bật, cần lập lại bộ số chu kỳ mốc.")
    lead(doc, "2. P4: gửi activation nhanh hơn.", "Đây là bước có lợi nhất còn lại. Lúc thiết kế P2 đã tìm ra hai nguyên nhân của 72 chu kỳ: chỉ có một làn gửi "
         "activation cho mỗi cụm, và bộ ghi trong PE nhận một giá trị mỗi chu kỳ dù một word chứa hai. Các việc cần làm:")
    bullets(doc, [
        "Viết bản thiết kế: các phương án (hai giá trị mỗi word, hoặc hai làn), tài nguyên, rủi ro timing. Chủ dự án duyệt trước khi sửa RTL.",
        "Sửa RTL sau một tham số, mặc định tắt, như đã làm với P2.",
        "Kiểm với cùng bộ cổng: đúng từng bit ở cả hai mức, hồi quy đầy đủ, Vivado đạt 4 ns."])
    pic(doc, "tiep_theo", 14.5, "Mức lợi dự kiến. Hai dòng dưới là số của mô hình, chưa đo")
    lead(doc, "3. P3: giữ weight trong PE.", "Tạm bỏ như đã giải thích ở mục ⟦s:buoc_12⟧. Xem lại nếu P4 làm việc gửi weight trở thành chỗ chậm nhất.")
    lead(doc, "4. P0c: đổi nhãn filter và quy tắc lồng nhau.", "Chỉ làm khi cần chạy cùng model trên bản dựng có số PE khác.")
    para(doc, "Ngoài kế hoạch, còn ba việc nên xếp lịch: sửa lỗi #58 và #59, thử gửi nối đuôi giữa các lượt (dòng giữa của ⟦h:tiep_theo⟧), và nạp weight của layer sau trong lúc layer "
              "này tính.")

    # ------------------------------------------------------------------------------------------------------------ 9
    sec(doc, "Điểm cần quyết định", 1, "quyet_dinh")
    table(doc, ["Câu hỏi", "Đề xuất", "Lý do"], [
        ["Bật mạch P2 chặng 2 làm mặc định?", "Có", "10 trong 12 ca đo mốc nhanh hơn, 2 ca nhỏ nhất không đổi; tài nguyên không tăng; vẫn tắt được bằng một tham số"],
        ["Làm P4 tiếp theo?", "Có, bắt đầu bằng bản thiết kế", f"Mô hình: thêm {change(d['model']['p4'][n50], T[n50, 'pa2'], 0)} ở mức 50 %, {change(d['model']['p4'][n25], T[n25, 'pa2'], 0)} ở mức 25 %"],
        ["Dùng mức nào cho các báo cáo sau?", "Vẫn đo cả hai", "Mức 50 % hợp với mạch hiện tại; mức 25 % sẽ hơn nếu có P4"]], widths=[5.4, 4.3, 7.4])
    note(doc, "Nguồn số liệu: doc/experiments/2026-12-19_nm0_p0.md, 2026-12-21_nm0_p1.md, 2026-12-23_p2_design.md, 2026-12-23_p2_pa1.md, 2026-12-24_p2_pa2.md, 2026-12-25_weight_columns/. Bộ sinh báo cáo: "
              "tools/report/make_progress_report_2026-12-25.py.")

    resolve(doc)
    tighten(doc)
    unused = set(nm.FIG_PATHS) - set(nm.FIG_NO)
    assert not unused, unused
    doc.save(OUT)
    print(OUT)


if __name__ == "__main__":
    build(only_figures="--figures" in sys.argv)
