"""Exercise the packaged file tools with independent snapshots over MCP stdio."""

import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

VERSION = sys.argv.pop(1)
ROOT = Path(__file__).resolve().parents[3] / "src/plugins/pdf" / VERSION
ROWS = [["名称", "Qty", "Cost"], ["苹果", "2", ""], ["Pear", "5", "4.50"]]


@unittest.skipIf(VERSION == "0.1.0", "Before the PDF file creation server")
class PdfTest(unittest.TestCase):
    def setUp(self):
        self.process = subprocess.Popen(
            [sys.executable, "-IB", ROOT / "server/files.py"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
        self.addCleanup(self.stop)
        self.assertEqual(self.rpc("initialize", {})["serverInfo"]["version"], VERSION)

    def stop(self):
        self.process.stdin.close()
        self.process.wait(timeout=10)
        self.process.stdout.close()

    def rpc(self, method, params):
        self.process.stdin.write(
            (
                json.dumps(dict(id=1, jsonrpc="2.0", method=method, params=params))
                + "\n"
            ).encode()
        )
        self.process.stdin.flush()
        return json.loads(self.process.stdout.readline())["result"]

    def call(self, name, files=(), *, error=False, old=False, existing=False, **kwargs):
        with tempfile.TemporaryDirectory(prefix="ash-file-tool-") as tmp:
            root = Path(tmp)
            read = name == "extract_tables"
            args = dict(kwargs)
            if read:
                path = root / "input"
                path.write_bytes(files[0])
                args.update(path=str(path), expected_sha256=None)
            else:
                path = root / "output"
                if existing:
                    path.write_bytes(b"keep")
                args.update(path=str(path), source_files=[])
                for index, data in enumerate(files):
                    src = root / f"input-{index}"
                    src.write_bytes(data)
                    args["source_files"].append(
                        dict(
                            path=str(src),
                            expected_sha256="0" * 64
                            if old
                            else hashlib.sha256(data).hexdigest(),
                        )
                    )
            result = self.rpc(
                "tools/call",
                dict(
                    name=name,
                    arguments=args,
                    _meta={
                        "ash/file": dict(
                            version=1 if read else 2, output=None if read else str(path)
                        )
                    },
                ),
            )
            for index, data in enumerate(files):
                self.assertEqual(
                    (root / ("input" if read else f"input-{index}")).read_bytes(), data
                )
            if error:
                self.assertTrue(result["isError"], result)
                if existing:
                    self.assertEqual(path.read_bytes(), b"keep")
                elif not read:
                    self.assertFalse(path.exists())
                return
            self.assertFalse(result["isError"], result)
            meta = json.loads(result["content"][0]["text"])
            data = path.read_bytes()
            self.assertEqual(meta["sha256"], hashlib.sha256(data).hexdigest())
            return meta if read else data

    def sample(self):
        return self.call(
            "create",
            title="季度报告",
            paper="A4",
            blocks=[
                dict(kind="table", rows=ROWS),
                dict(kind="page_break"),
                dict(kind="heading", text="Second"),
                dict(kind="paragraph", text="<img src='never'/> & 中文"),
            ],
        )

    def test_catalog_and_unmediated_request(self):
        manifest = json.loads((ROOT / "plugin.json").read_bytes())["extensions"][
            "io.github.chogng.ash"
        ]
        tools = self.rpc("tools/list", {})["tools"]
        self.assertEqual(
            [t["name"] for t in tools], manifest["servers"]["pdf-files"]["tools"]
        )
        for tool in tools:
            self.assertEqual(tool["_meta"]["ash/toolNamespace"], "pdf")
            self.assertEqual(
                tool["annotations"]["readOnlyHint"], tool["name"] == "extract_tables"
            )
        reply = self.rpc(
            "tools/call",
            dict(
                name="create",
                arguments=dict(
                    path="unsafe.pdf",
                    source_files=[],
                    title="X",
                    paper="A4",
                    blocks=[dict(kind="heading", text="Title")],
                ),
            ),
        )
        self.assertTrue(reply["isError"])

    def test_create_table_and_literal_markup(self):
        from pypdf import PdfReader

        data = self.sample()
        pdf = PdfReader(io.BytesIO(data))
        self.assertEqual(len(pdf.pages), 2)
        self.assertIn("季度报告", pdf.pages[0].extract_text())
        self.assertIn("never", pdf.pages[1].extract_text())
        result = self.call("extract_tables", [data], page=1)
        self.assertEqual(result["tables"], [dict(method="grid", rows=ROWS)])
        self.assertFalse(result["truncated"])
        self.assertEqual(self.call("extract_tables", [data], page=2)["tables"], [])
        self.call("extract_tables", [data], page=3, error=True)

    def test_grid_drawn_one_cell_at_a_time(self):
        from reportlab.pdfgen.canvas import Canvas

        buf = io.BytesIO()
        canvas = Canvas(buf)
        rows = [["Code", "Note", "Total"], ["001", "", "12"], ["002", "Pen", "0"]]
        for i, row in enumerate(rows):
            for j, value in enumerate(row):
                x, y = 40 + 80 * j, 740 - 20 * i
                canvas.rect(x, y, 80, 20)
                if value:
                    canvas.drawString(x + 4, y + 5, value)
        canvas.save()
        result = self.call("extract_tables", [buf.getvalue()], page=1)
        self.assertEqual(result["tables"], [dict(method="grid", rows=rows)])

    def test_alignment_and_no_text(self):
        from reportlab.pdfgen.canvas import Canvas

        buf = io.BytesIO()
        c = Canvas(buf)
        for y, left, right in [(740, "Item", "Total"), (720, "Pen", "12")]:
            c.drawString(40, y, left)
            c.drawString(180, y, right)
        c.showPage()
        c.showPage()
        c.save()
        data = buf.getvalue()
        table = self.call("extract_tables", [data], page=1)["tables"][0]
        self.assertEqual(
            table, dict(method="alignment", rows=[["Item", "Total"], ["Pen", "12"]])
        )
        self.assertFalse(self.call("extract_tables", [data], page=2)["text_layer"])

    def test_page_order_and_rotation(self):
        from pypdf import PdfReader

        original = self.sample()
        reverse = self.call("split", [original], pages=[2, 1])
        first = self.call("split", [original], pages=[1])
        joined = self.call("merge", [reverse, first])
        rotated = self.call("rotate", [joined], pages=[1, 3], degrees=90)
        pdf = PdfReader(io.BytesIO(rotated))
        self.assertEqual([p.rotation for p in pdf.pages], [90, 0, 90])
        self.assertIn("Second", pdf.pages[0].extract_text())
        self.assertIn("季度报告", pdf.pages[2].extract_text())
        again = self.call("rotate", [rotated], pages=[], degrees=270)
        self.assertEqual(
            [p.rotation for p in PdfReader(io.BytesIO(again)).pages], [0, 270, 0]
        )

    def test_reject_invalid_inputs_and_overwrite(self):
        from pypdf import PdfWriter

        original = self.sample()
        for pages in ([], [1, 1], [3], [True]):
            self.call("split", [original], pages=pages, error=True)
        self.call("merge", [original, original], old=True, error=True)
        self.call("merge", [original, b"corrupt"], error=True)
        self.call("rotate", [original], pages=[], degrees=45, error=True)
        self.call("split", [original], pages=[1], existing=True, error=True)
        self.call(
            "create",
            title="Test",
            paper="Letter",
            blocks=[dict(kind="table", rows=[["A", "B"], ["1", "2", "3"]])],
            error=True,
        )
        writer = PdfWriter()
        writer.add_blank_page(width=120, height=120)
        writer.encrypt("locked")
        buf = io.BytesIO()
        writer.write(buf)
        self.call("split", [buf.getvalue()], pages=[1], error=True)


if __name__ == "__main__":
    unittest.main()
