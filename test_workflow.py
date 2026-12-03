"""Run with python -m unittest. All files and accounts are isolated from real projects."""

import os
import sys
import tempfile
import time
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from docx import Document

tmp = tempfile.TemporaryDirectory()
os.environ["ICF_DATA"] = tmp.name
for name in ("DATABASE_URL", "DEEPSEEK_API_KEY", "ICF_EMBED_URL", "ICF_HTTPS"):
    os.environ.pop(name, None)
sys.path.insert(0,str(Path(__file__).parent/".deps"))
from fastapi.testclient import TestClient

import app


class Workflow(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app.app)
        self.user = self.id()
        self.login(self.client, self.user)

    def login(self, client, name):
        r = client.post(
            "/api/auth", json=dict(name=name, password="example-only", register=True)
        )
        self.assertEqual(r.status_code, 200, r.text)

    def wait(self, status):
        for _ in range(250):
            self.p = self.client.get(self.path).json()
            if self.p["status"] == status:
                return
            if self.p["status"] == "error":
                break
            time.sleep(0.04)
        self.fail(str(self.p)[:500])

    def update(self, action, **kwargs):
        r = self.client.post(
            self.path, json=dict(action=action, version=self.p["version"], **kwargs)
        )
        self.assertEqual(r.status_code, 200, r.text[:400])
        self.p = r.json()

    def test_pdf_and_isolation(self):
        self.path = "/api/projects/" + self.client.post("/api/sample").json()["id"]
        self.wait("configure")
        self.assertTrue(self.p["candidates"])
        self.assertEqual(
            self.client.get(self.path + "/page/1").headers["content-type"], "image/png"
        )
        other = TestClient(app.app)
        self.login(other, self.user + "2")
        for suffix in ("", "/sources", "/page/1", "/export"):
            self.assertEqual(other.get(self.path + suffix).status_code, 404)
        self.update("generate", groups=["甲组"])
        self.wait("ready")
        block = next(b for b in self.p["blocks"] if b["anchor"] == 31)
        self.assertTrue(block["refs"])
        i = block["id"]
        stale = self.p["version"]
        self.update("edit", ids=[i], text="请家长带回记录卡。")
        self.assertEqual(
            self.client.post(
                self.path, json={"action": "meta", "version": stale}
            ).status_code,
            409,
        )
        self.update("suggest", ids=[i], text="将家长替换为您", scope="one")
        self.wait("ready")
        self.assertEqual(self.p["proposals"][0]["text"], "请您带回记录卡。")
        self.update("accept", ids=[i])
        self.update("meta", meta={"项目编号": "DEMO-ICF"})
        doc = Document(BytesIO(self.client.get(self.path + "/export").content))
        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("请您带回记录卡。", text)
        self.assertIn("法定代理人签名", text)
        self.assertNotIn("XXXX", doc.sections[0].header.paragraphs[0].text)
        self.assertIn("DEMO-ICF", doc.sections[0].header.paragraphs[0].text)
        self.assertNotIn("参考方案内容进行修正", text)
        self.assertNotIn("XXXX", text)

    @unittest.skipUnless(os.getenv("ICF_TEST_OCR"), "Requires local Chinese OCR")
    def test_scanned_pdf(self):
        with app.pymupdf.open() as source, app.pymupdf.open() as scan:
            original = source.new_page()
            original.insert_text((45, 100), "研究目的", fontname="china-s", fontsize=24)
            page = scan.new_page()
            page.insert_image(page.rect, stream=original.get_pixmap().tobytes())
            response = self.client.post(
                "/api/projects", files={"file": ("scan.pdf", scan.tobytes())}
            )
        self.path = "/api/projects/" + response.json()["id"]
        self.wait("configure")
        items = self.client.get(self.path + "/sources").json()
        self.assertTrue(
            any(
                "研究目的" in c["text"] and c["box"] and c["kind"] == "OCR"
                for c in items
            )
        )

    def test_old_suggestion_cannot_overwrite_new_manual_edit(self):
        self.path = "/api/projects/" + self.client.post("/api/sample").json()["id"]
        self.wait("configure")
        self.update("generate", groups=["乙组"])
        self.wait("ready")
        self.assertFalse(
            any("记录卡" in b["text"] for b in self.p["blocks"] if b["anchor"] == 31)
        )
        self.update("suggest", ids=["31-0"], text="改为：建议稿")
        self.wait("ready")
        self.update("edit", ids=["31-0"], text="最新人工版本")
        response = self.client.post(
            self.path,
            json={"action": "accept", "version": self.p["version"], "ids": ["31-0"]},
        )
        self.assertEqual(response.status_code, 409)
        self.update("reject", ids=["31-0"])
        self.assertEqual(
            next(b["text"] for b in self.p["blocks"] if b["id"] == "31-0"),
            "最新人工版本",
        )

    def test_word_with_mock_model(self):
        doc = Document()
        doc.add_heading("研究目的", 1)
        doc.add_paragraph("研究目的为了解家长的阅读体验。")
        table = doc.add_table(rows=2, cols=2)
        for i, v in enumerate(["访视", "适用人群", "第一次访视", "甲组"]):
            table.cell(i // 2, i % 2).text = v
        buf = BytesIO()
        doc.save(buf)
        r = self.client.post(
            "/api/projects", files={"file": ("test.docx", buf.getvalue())}
        )
        self.path = "/api/projects/" + r.json()["id"]
        self.wait("configure")
        self.assertTrue(
            any(
                c["kind"] == "表格"
                for c in self.client.get(self.path + "/sources").json()
            )
        )

        def model(data):
            if "visits" in data["返回格式"]:
                return {"visits": []}
            return {
                "paragraphs": [
                    {
                        "text": "家长的阅读体验",
                        "refs": [1] if data["任务"] == "试验目的" else [99999],
                    }
                ]
            }

        with (
            patch.dict(os.environ, DEEPSEEK_API_KEY="mock"),
            patch.object(app.writing, "ask", model),
        ):
            self.update("generate", groups=["甲组"])
            self.wait("ready")
        self.assertFalse(self.p["failed"])
        blocks = {b["anchor"]: b for b in self.p["blocks"]}
        self.assertEqual(blocks[24]["refs"], [1])
        self.assertIn("待确认", blocks[31]["text"])
        self.assertFalse(blocks[31]["refs"])


def tearDownModule():
    app.pool.shutdown(wait=True)
    app.db.dispose()
    tmp.cleanup()
