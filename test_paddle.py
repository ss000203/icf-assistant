import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf as pdf

import documents


@patch.dict(os.environ, ICF_PADDLE_URL="http://ocr:8000")
class PaddlePages(unittest.TestCase):
    def parse(self, native=False):
        with tempfile.TemporaryDirectory() as tmp, pdf.open() as doc:
            page = doc.new_page(width=200, height=100)
            if native:
                page.insert_text((4, 20), "Native text " * 4, fontsize=6)
            page.set_rotation(90)
            path = Path(tmp) / "sample.pdf"
            doc.save(path)
            return documents.parse(path)

    @patch("paddle_client.httpx.post")
    def test_table_and_note_on_rotated_scan(self, post):
        table = (
            '<table><tr><th colspan="2">项目</th><th>访视一</th></tr>'
            '<tr><td rowspan="2">检查</td><td>身高</td><td>是</td></tr>'
            "<tr><td>体重</td><td></td></tr></table>"
        )
        post.return_value.json.return_value = {
            "blocks": [
                dict(
                    block_label="table",
                    block_content=table,
                    block_bbox=[28, 56, 252, 280],
                ),
                dict(
                    block_label="footnote",
                    block_content="仅 必 要 时",
                    block_bbox=[28, 280, 252, 300],
                ),
            ]
        }
        chunks, warnings = self.parse()
        self.assertIn("PaddleOCR-VL", warnings[0])
        self.assertEqual(chunks[2]["text"], "项目 | 项目 | 访视一\n检查 | 体重 |")
        self.assertEqual(chunks[2]["kind"], "表格")
        self.assertEqual(chunks[3]["kind"], "注释")
        self.assertEqual(chunks[3]["text"], "仅必要时")
        for actual, expected in zip(chunks[0]["box"], [0.1, 0.1, 0.8, 0.4]):
            self.assertAlmostEqual(actual, expected, places=4)
        self.assertTrue(post.call_args.kwargs["content"].startswith(b"\x89PNG"))

    @patch("paddle_client.httpx.post", side_effect=TimeoutError)
    @patch("documents.recognize", return_value=[([1, 2, 30, 40], "备用识别")])
    def test_fallback_is_visible(self, local, post):
        chunks, warnings = self.parse()
        self.assertEqual(chunks[0]["text"], "备用识别")
        self.assertIn("已尝试", warnings[0])
        local.assert_called_once()

    @patch("paddle_client.httpx.post")
    def test_native_pdf_stays_local(self, post):
        chunks, _ = self.parse(native=True)
        self.assertEqual(chunks[0]["kind"], "正文")
        post.assert_not_called()

    @unittest.skipUnless(
        os.getenv("ICF_TEST_PADDLE"), "Requires a running PaddleOCR-VL service"
    )
    def test_real_scan_without_fallback(self):
        with tempfile.TemporaryDirectory() as tmp, pdf.open() as doc, pdf.open() as src:
            original = src.new_page(width=400, height=200)
            original.insert_text((35, 90), "研究目的", fontname="china-s", fontsize=32)
            page = doc.new_page(width=400, height=200)
            page.insert_image(page.rect, stream=original.get_pixmap().tobytes())
            table = src.new_page(width=480, height=320)
            table.insert_text((30, 45), "访视安排", fontname="china-s", fontsize=22)
            for x in (30, 170, 310, 450):
                table.draw_line((x, 70), (x, 220))
            for y in (70, 120, 170, 220):
                table.draw_line((30, y), (450, y))
            for i, row in enumerate(
                [
                    ("检查项目", "首次访视", "第二次访视"),
                    ("身高", "需要", "无需"),
                    ("体重", "需要", "需要"),
                ]
            ):
                for j, value in enumerate(row):
                    table.insert_text(
                        (45 + 140 * j, 103 + 50 * i),
                        value,
                        fontname="china-s",
                        fontsize=18,
                    )
            table.insert_text(
                (30, 252), "注：以上为虚构示例。", fontname="china-s", fontsize=15
            )
            page = doc.new_page(width=480, height=320)
            page.insert_image(
                page.rect, stream=table.get_pixmap(matrix=pdf.Matrix(2, 2)).tobytes()
            )
            path = Path(tmp) / "scan.pdf"
            doc.save(path)
            with patch.dict(os.environ, ICF_PADDLE_URL=os.environ["ICF_TEST_PADDLE"]):
                chunks, warnings = documents.parse(path)
            self.assertTrue(any("使用 PaddleOCR-VL" in w for w in warnings), warnings)
            self.assertTrue(any("研究目的" in c["text"] and c["box"] for c in chunks))
            self.assertTrue(
                any(
                    c["page"] == 2
                    and c["kind"] == "表格"
                    and c["box"]
                    and "首次访视" in c["text"]
                    and "身高 | 需要 | 无需" in c["text"]
                    for c in chunks
                ),
                (warnings, chunks),
            )
