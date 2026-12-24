"""Run from the registry root. Set ASH_TEST_NODE, ASH_TEST_PYTHON and
ASH_TEST_PDF_WORKER for real managed-runtime rendering tests."""

import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAIAAAABCAIAAAB7QOjdAAAAD0lEQVR4nGNUzuxgYGAAAAUNARa/vdbBAAAAAElFTkSuQmCC"
PACKAGES = {
    "docs/0.14.0": (
        "word",
        "docx",
        "document",
        [
            {
                "type": "setPageLayout",
                "section": 1,
                "orientation": "landscape",
                "paper": "A4",
                "left": 48,
                "right": 48,
                "top": 48,
                "bottom": 48,
            },
            {"type": "append", "text": "中文 42"},
            {
                "type": "insertImage",
                "png": PNG,
                "width": 84,
                "alt": "Sample",
                "caption": "Figure 1",
            },
        ],
    ),
    "sheets/0.8.0": (
        "excel",
        "xlsx",
        "book",
        [
            {"type": "addSheet", "sheet": "Test"},
            {
                "type": "setValues",
                "sheet": "Test",
                "range": "A1:B3",
                "values": [["Month", "中文"], ["Jan", 42], ["Feb", 50]],
            },
            {
                "type": "setFormula",
                "sheet": "Test",
                "range": "B4",
                "formula": "=SUM(B2:B3)",
            },
            {
                "type": "addChart",
                "sheet": "Test",
                "chartType": "line",
                "title": "Trend",
                "range": "A1:B3",
                "anchor": "A6",
            },
            {"type": "recalculate"},
        ],
    ),
    "slides/0.8.0": (
        "powerpoint",
        "pptx",
        "deck",
        [
            {"type": "addSlide", "title": "中文 42", "body": "Test"},
            {"type": "addSlide", "title": "Second"},
            {
                "type": "addImage",
                "slide": 2,
                "png": PNG,
                "fit": "cover",
                "alt": "Sample",
                "left": 140,
                "top": 190,
                "width": 120,
                "height": 120,
            },
        ],
    ),
}
NODE = os.getenv("ASH_TEST_NODE")
PYTHON = os.getenv("ASH_TEST_PYTHON")
WORKER = os.getenv("ASH_TEST_PDF_WORKER")


def exchange(package, method, params=None):
    request = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    result = subprocess.run(
        [NODE or "node", "--no-global-search-paths", package / "server/preview.mjs"],
        input=json.dumps(request) + "\n",
        capture_output=True,
        text=True,
        check=True,
        timeout=180,
        env={**os.environ, "ASH_FILE_RUNTIME": WORKER or "/missing"},
    )
    return json.loads(result.stdout)["result"]


def call(package, path, digest, page=1, size="thumbnail", output=None):
    return exchange(
        package,
        "tools/call",
        {
            "name": "render_page",
            "arguments": {
                "path": str(path),
                "expected_sha256": digest,
                "page": page,
                "size": size,
            },
            "_meta": {"ash/file": {"version": 1, "output": output}},
        },
    )


class OfficePreview(unittest.TestCase):
    def test_declared_read_only_preview(self):
        for release, (namespace, *_) in PACKAGES.items():
            package = ROOT / "src/plugins" / release
            manifest = json.loads((package / "plugin.json").read_bytes())
            ash = manifest["extensions"]["io.github.chogng.ash"]
            server = json.loads((package / "mcp.json").read_bytes())["mcpServers"][
                namespace
            ]
            self.assertEqual(
                (package / server["command"]).read_bytes(),
                (ROOT / "tools/office/preview.mjs").read_bytes(),
            )
            self.assertEqual(
                ash["metadata"]["ash/file-tools"][namespace],
                {"version": 1, "runtime": "pdfium", "tools": {"render_page": "read"}},
            )
            (tool,) = exchange(package, "tools/list")["tools"]
            self.assertEqual(tool["_meta"]["ash/toolNamespace"], namespace)
            self.assertEqual([tool["name"]], ash["servers"][namespace]["tools"])
            self.assertTrue(tool["annotations"]["readOnlyHint"])
            self.assertIn(
                "mcp_ash_" + namespace + "_render_page",
                (package / "skills" / namespace / "SKILL.md").read_text(),
            )
            unmediated = exchange(
                package,
                "tools/call",
                {
                    "name": "render_page",
                    "arguments": {
                        "path": str(package / "README.md"),
                        "expected_sha256": "0" * 64,
                        "page": 1,
                        "size": "full",
                    },
                },
            )
            self.assertIn("snapshot", unmediated["content"][0]["text"])
            with tempfile.TemporaryDirectory(prefix="ash-file-tool-") as directory:
                path = Path(directory) / "input"
                path.write_bytes(b"stale")
                for kwargs in ({"page": 0}, {"size": "huge"}, {"output": "overwrite"}):
                    self.assertTrue(call(package, path, "0" * 64, **kwargs)["isError"])
                self.assertEqual(list(path.parent.iterdir()), [path])
                self.assertIn(
                    "changed", call(package, path, "0" * 64)["content"][0]["text"]
                )

    @unittest.skipUnless(
        NODE and PYTHON and WORKER, "Requires Ash managed runtime pair and PDFium"
    )
    def test_real_saved_pages(self):
        for release, (_, ext, writer, edits) in PACKAGES.items():
            package = ROOT / "src/plugins" / release
            with (
                self.subTest(ext=ext),
                tempfile.TemporaryDirectory(prefix="ash-file-tool-") as directory,
            ):
                path = Path(directory) / "input"
                subprocess.run(
                    [
                        PYTHON,
                        "-IB",
                        "-c",
                        """
import json, runpy, sys
from pathlib import Path
module, writer, edits, output = sys.argv[1:]
sys.path.insert(0, str(Path(module).parent))
Path(output).write_bytes(runpy.run_path(module)['render_' + writer](None, json.loads(edits)))
""",
                        package / "server/writer.py",
                        writer,
                        json.dumps(edits),
                        path,
                    ],
                    check=True,
                )
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                page = 2 if ext == "pptx" else 1
                size = "thumbnail" if ext == "xlsx" else "full"
                result = call(package, path, digest, page, size)
                self.assertFalse(result.get("isError"), result)
                meta, image = result["content"]
                info = json.loads(meta["text"])
                self.assertEqual(
                    (info["sha256"], info["page"], info["page_count"]),
                    (digest, page, page),
                )
                self.assertEqual(image["mimeType"], "image/png")
                png = base64.b64decode(image["data"], validate=True)
                self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
                edge = max(int.from_bytes(png[i : i + 4], "big") for i in (16, 20))
                if ext == "docx":
                    self.assertGreater(info["width"], info["height"])
                self.assertEqual(edge, max(info["width"], info["height"]))
                self.assertLessEqual(edge, 384 if size == "thumbnail" else 1600)
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)
                self.assertFalse((path.parent / "output").exists())
                if ext == "pptx":
                    with tempfile.TemporaryDirectory(
                        prefix="ash-file-tool-"
                    ) as invalid:
                        other = Path(invalid) / "input"
                        other.write_bytes(path.read_bytes())
                        self.assertTrue(call(package, other, digest, page=3)["isError"])


if __name__ == "__main__":
    unittest.main()
