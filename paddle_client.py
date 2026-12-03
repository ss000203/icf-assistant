"""Convert PaddleOCR-VL page blocks into the same evidence format as native PDF text."""

import re

import httpx
import pymupdf as pdf
from lxml import html


def table_rows(content):
    # Repeat merged headings and keep empty cells so visit columns stay aligned.
    if not re.search(r"<tr\b", content, re.IGNORECASE):
        yield content
        return
    tree = html.fragment_fromstring(content, create_parent=True)
    spans = {}
    header = None
    for tr in tree.xpath(".//tr"):
        row = {i: value for i, (left, value) in spans.items()}
        spans = {i: (left - 1, v) for i, (left, v) in spans.items() if left > 1}
        col = 0
        for cell in tr.xpath("./th|./td"):
            while col in row:
                col += 1
            value = " ".join(" ".join(cell.itertext()).split())
            height = int(cell.get("rowspan", "1"))
            for _ in range(min(256, max(1, int(cell.get("colspan", "1"))))):
                row[col] = value
                if height > 1:
                    spans[col] = (height, value)
                col += 1
        if row and any(row.values()):
            line = " | ".join(row.get(i, "") for i in range(max(row) + 1))
            yield f"{header}\n{line}" if header else line
            header = header or line


def recognize(url, page):
    scale = min(2.8, 3200 / max(page.rect.width, page.rect.height))
    pix = page.get_pixmap(matrix=pdf.Matrix(scale, scale), colorspace=pdf.csRGB)
    response = httpx.post(
        url.rstrip("/") + "/recognize",
        content=pix.tobytes("png"),
        headers={"Content-Type": "image/png"},
        timeout=httpx.Timeout(300, connect=4),
        trust_env=False,
    )
    response.raise_for_status()
    rows = []
    for block in response.json()["blocks"]:
        label = block["block_label"]
        content = block["block_content"].strip()
        if not content:
            continue
        rect = pdf.Rect(block["block_bbox"]) & pdf.Rect(0, 0, pix.width, pix.height)
        if rect.is_empty:
            continue
        # The rendered image already includes PDF rotation. put() expects unrotated points.
        rect = rect * pdf.Matrix(
            page.rect.width / pix.width, page.rect.height / pix.height
        )
        box = rect * page.derotation_matrix
        if label == "table":
            rows.extend((box, line, "表格") for line in table_rows(content))
        else:
            kind = "注释" if label in ("footnote", "table_footnote") else "OCR"
            rows.append((box, content, kind))
    return rows
