"""Parse evidence with stable source IDs and render the approved draft into the supplied SOP."""

import json
import os
import re
import subprocess
import tempfile
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pymupdf as pdf
from docx import Document
from docx.oxml.ns import qn
from docx.shared import Pt
from docx.table import Table

import paddle_client

ROOT = Path(__file__).parent
TEMPLATE = ROOT / "template.docx"
# Each entry replaces a contiguous range of paragraphs in SOP-CTR-079-A03, revision 03.
# Instructions and example values in those ranges never become facts.
SLOTS = {
    0: (0, "试验简称", "研究名称 试验名称 项目名称"),
    7: (7, "邀请说明", "申办者 研究名称 试验名称"),
    14: (14, "试验背景", "研究背景 立题依据 疾病 背景"),
    17: (17, "试验药物介绍", "试验疫苗 产品介绍 试验药物"),
    20: (20, "试验药物名称", "试验药物 试验疫苗 名称"),
    21: (21, "对照药品", "对照药 对照疫苗 安慰剂"),
    24: (24, "试验目的", "主要目的 试验目的 研究目的"),
    27: (
        28,
        "试验概况与参加条件",
        "研究设计 试验设计 入组 样本量 参加条件 入选 分组 随机",
    ),
    31: (47, "逐次访视安排", "访视 随访 流程表 日记卡 采集 筛选 留观 检查 脚注"),
    50: (58, "风险与可能的不适", "风险 不良反应 不适 过敏 注意事项"),
    60: (60, "可能的获益", "获益 受益"),
    63: (65, "费用、补偿和保险", "费用 补偿 补助 保险 赔偿"),
    80: (80, "其他预防措施", "替代 预防措施 其他选择"),
    95: (95, "检测结果反馈", "检测结果 结果反馈"),
    98: (99, "样本保存与后续使用", "样本保存 保存期限 剩余样本 销毁 二次利用"),
    102: (102, "其他需告知事项", "应急处理 其他事项 新信息"),
    106: (107, "研究者联系方式", "研究者 联系电话 联系人"),
    111: (111, "伦理委员会联系方式", "伦理委员会 联系电话"),
}
HEADERS = {
    2,
    12,
    13,
    16,
    19,
    23,
    26,
    30,
    49,
    72,
    79,
    82,
    94,
    97,
    101,
    104,
    109,
    112,
    115,
    123,
    130,
    135,
}
META = ["项目编号", "ICF 版本号", "ICF 版本日期"]


def layout():
    blocks = []
    skip = -1
    for i, p in enumerate(Document(TEMPLATE).paragraphs):
        if i <= skip:
            continue
        if i in SLOTS:
            skip, label, _ = SLOTS[i]
            blocks.append(dict(id=str(i), anchor=i, label=label, kind="slot"))
        elif p.text.strip():
            text = "1.13.其他" if i == 101 else p.text
            blocks.append(
                dict(
                    id=str(i),
                    anchor=i,
                    kind="heading" if i in HEADERS else "fixed",
                    text=text,
                    refs=[],
                    origin="内置模板",
                )
            )
    return blocks


def export(state):
    doc = Document(TEMPLATE)
    paragraphs = doc.paragraphs
    grouped = {}
    for b in state["blocks"]:
        if b["kind"] == "slot":
            grouped.setdefault(b["anchor"], []).append(b["text"])
    paragraphs[101].text = "1.13.其他"
    for index in (*SLOTS, 101):
        for shading in paragraphs[index]._p.xpath("./w:pPr//w:shd"):
            shading.getparent().remove(shading)
    for start, (end, label, _) in SLOTS.items():
        target = paragraphs[start]
        lines = "\n".join(grouped.get(start, [])).splitlines() or [
            "【待补充：" + label + "】"
        ]
        for line in lines[:-1]:
            added = target.insert_paragraph_before(line, style=target.style)
            added.runs[0].font.size = Pt(12)
            added.paragraph_format.first_line_indent = (
                target.paragraph_format.first_line_indent
            )
        target.text = lines[-1]
        target.runs[0].font.size = Pt(16 if start == 0 else 12)
        target.runs[0].bold = start == 0
        for extra in paragraphs[start + 1 : end + 1]:
            extra._element.getparent().remove(extra._element)
    # Preserve the logo and running page fields when replacing header text.
    for s in doc.sections:
        p = s.header.paragraphs[0]
        for t in p._p.iter(qn("w:t")):
            t.text = ""
        p.add_run(
            "    ".join(k + "：" + (state["meta"].get(k) or "【待补充】") for k in META)
        ).font.size = Pt(9)
    doc.core_properties.author = ""
    doc.core_properties.last_modified_by = ""
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def recognize(page):
    if os.name != "nt":
        try:
            tp = page.get_textpage_ocr(language="chi_sim+eng", dpi=200, full=True)
            return [(b[:4], b[4]) for b in page.get_text("blocks", textpage=tp)]
        except Exception:
            return []
    with tempfile.TemporaryDirectory() as tmp:
        img = Path(tmp) / "page.png"
        scale = min(2.8, 3200 / max(page.rect.width, page.rect.height))
        page.get_pixmap(matrix=pdf.Matrix(scale, scale)).save(str(img))
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-File",
                str(ROOT / "ocr.ps1"),
                str(img),
            ],
            capture_output=True,
            timeout=75,
        )
        if result.returncode:
            return []
        return [
            ([n / scale for n in row["box"]], row["text"])
            for row in json.loads(result.stdout.decode("utf-8-sig"))
        ]


def parse(path):
    chunks, warnings = [], []
    heading = "方案正文"

    def add(text, loc, page=None, box=None, kind="正文"):
        nonlocal heading
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text).strip()
        if not text:
            return
        if len(text) < 60 and re.match(
            r"^(第.{1,8}[章节]|\d+(\.\d+)*[、.．\s]+)", text
        ):
            heading = text
        for i in range(0, len(text), 1300):
            chunks.append(
                dict(
                    id=len(chunks),
                    text=text[i : i + 1300],
                    heading=heading,
                    loc=loc,
                    page=page,
                    box=box,
                    kind=kind,
                )
            )

    if path.suffix == ".docx":
        with ZipFile(path) as z:
            if sum(i.file_size for i in z.infolist()) > 120_000_000:
                raise ValueError("解压后文档过大，请精简后重试。")
            if any(n.startswith("word/media/") for n in z.namelist()):
                warnings.append(
                    "Word 图片请对照原件核实。若关键内容在图片内，可上传 PDF。"
                )
            notes = [
                n
                for n in ("word/footnotes.xml", "word/endnotes.xml")
                if n in z.namelist()
            ]
            from xml.etree import ElementTree

            footnotes = [
                t
                for n in notes
                for t in ElementTree.fromstring(z.read(n))
                if t.attrib.get(qn("w:id"), "").isdigit()
            ]
        doc = Document(path)
        for i, item in enumerate(doc.iter_inner_content(), 1):
            if isinstance(item, Table):
                rows = [
                    " | ".join(c.text.strip() for c in row.cells) for row in item.rows
                ]
                for j, row in enumerate(rows):
                    add(
                        (rows[0] + "\n" if j else "") + row,
                        f"表格 · 文档块 {i} · 第 {j + 1} 行",
                        kind="表格",
                    )
            else:
                if item.style and item.style.name.startswith("Heading"):
                    heading = item.text[:100]
                add(item.text, f"文档块 {i}")
        for i, n in enumerate(footnotes, 1):
            add(
                "".join(t.text or "" for t in n.iter(qn("w:t"))),
                f"注释 {i}",
                kind="注释",
            )
    else:
        with pdf.open(path) as doc:
            if doc.needs_pass:
                raise ValueError("请上传可直接打开的 PDF。")
            for i, page in enumerate(doc, 1):

                def put(box, text, kind):
                    rect = pdf.Rect(box) * page.rotation_matrix
                    w, h = page.rect.width, page.rect.height
                    add(
                        text,
                        f"第 {i} 页",
                        i,
                        [rect.x0 / w, rect.y0 / h, rect.width / w, rect.height / h],
                        kind,
                    )

                blocks = [
                    b
                    for b in page.get_text("blocks", sort=True)
                    if b[6] == 0 and b[4].strip()
                ]
                rows = []
                if sum(len(b[4]) for b in blocks) < 30:
                    url = os.getenv("ICF_PADDLE_URL")
                    engine = "PaddleOCR-VL"
                    if url:
                        try:
                            rows = paddle_client.recognize(url, page)
                        except Exception:
                            rows = []
                    if not rows:
                        engine = "Windows OCR" if os.name == "nt" else "Tesseract OCR"
                        try:
                            rows = [(box, line, "OCR") for box, line in recognize(page)]
                        except Exception:
                            rows = []
                        if url:
                            warnings.append(
                                f"第 {i} 页 PaddleOCR-VL 未返回可用内容，已尝试 {engine}。"
                            )
                    for box, line, kind in rows:
                        line = re.sub(r"(?<=[一-龥])[ \t　]+(?=[一-龥])", "", line)
                        put(box, line, kind)
                    warnings.append(
                        f"第 {i} 页"
                        + (
                            f"使用 {engine}，请核对数字和表格。"
                            if rows
                            else "可读取文字较少，请核对原件。"
                        )
                    )
                for b in blocks:
                    if not any(b[4].strip() in line for _, line, _ in rows):
                        put(b[:4], b[4], "正文")
                if any(kind == "表格" for _, _, kind in rows):
                    continue
                try:
                    tables = page.find_tables().tables
                    for table in tables:
                        rows = [
                            " | ".join(x or "" for x in row) for row in table.extract()
                        ]
                        for j, row in enumerate(rows):
                            put(table.bbox, (rows[0] + "\n" if j else "") + row, "表格")
                except Exception:
                    warnings.append(f"第 {i} 页表格需人工核对。")
    if not chunks:
        raise ValueError("未读到正文。请检查文件或将扫描件转换为可搜索的 PDF。")
    return chunks, warnings
