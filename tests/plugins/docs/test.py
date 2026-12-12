"""Exercise the versioned Docs payload as a stdio client without importing it."""

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[3]
VERSION = sys.argv.pop(1)
CATALOG = json.loads((ROOT / f"catalog/plugins/docs/{VERSION}.json").read_bytes())
PACKAGE = ROOT / "src/plugins/docs" / VERSION


def document(path, body):
    xml = (
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", xml)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def call(**arguments):
    return "tools/call", {"name": "docs_read", "arguments": arguments}


def run_server(*requests):
    entry = next(c for c in CATALOG["capabilities"] if c["kind"] == "mcp" and c["id"] == "docs")
    server = json.loads((PACKAGE / entry["path"]).read_bytes())
    command = [str(PACKAGE / server["command"]), *server["args"]]
    if sys.platform == "win32":
        command.insert(0, sys.executable)
    lines = []
    for index, (method, params) in enumerate(requests):
        request = {"jsonrpc": "2.0", "method": method, "params": params}
        if not method.startswith("notifications/"):
            request["id"] = index
        lines.append(json.dumps(request))
    result = subprocess.run(
        command,
        cwd=PACKAGE,
        input=("\n".join(lines) + "\n").encode(),
        capture_output=True,
        timeout=10,
        check=True,
    )
    return [json.loads(line) for line in result.stdout.splitlines()]


def content(reply):
    result = reply["result"]
    if result["isError"]:
        raise AssertionError(result["content"])
    return json.loads(result["content"][0]["text"])


class DocsPluginTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "项目 周报.docx"
        self.path = str(self.file)

    def test_docs_identity_and_editor_connector(self):
        self.assertEqual(CATALOG["id"], "marketplace/docs")
        self.assertEqual(CATALOG["version"], VERSION)
        entry = next(c for c in CATALOG["capabilities"] if c["kind"] == "connector")
        connector = json.loads((PACKAGE / entry["path"]).read_bytes())
        legacy = VERSION == "0.1.0"
        provider = VERSION not in {"0.1.0", "0.2.0"}
        expected = "document-provider" if provider else ("local-docx" if legacy else "word-app")
        self.assertEqual(entry["id"], expected)
        self.assertEqual(connector, {
            "schemaVersion": 1,
            "id": entry["id"],
            "displayName": "Local Word document" if legacy else "Microsoft Word",
            "authentication": "none",
            **({"mcpServer": expected} if provider else {}),
        })
        skill = next(c for c in CATALOG["capabilities"] if c["kind"] == "skill")
        self.assertEqual(skill["id"], "docs")
        self.assertTrue((PACKAGE / skill["path"] / "SKILL.md").is_file())

    @unittest.skipIf(VERSION in {"0.1.0", "0.2.0"}, "Before the packaged provider")
    def test_local_provider_is_app_only_and_never_reads_an_unknown_binding(self):
        capability = next(c for c in CATALOG["capabilities"]
                          if c["kind"] == "mcp" and c["id"] == "document-provider")
        server = json.loads((PACKAGE / capability["path"]).read_bytes())
        self.assertEqual(server["transport"], "stdio")
        self.assertTrue((PACKAGE / "server/word.ps1").is_file())
        node = shutil.which("node")
        self.assertIsNotNone(node, "Node.js is required to test the app-only provider")
        requests = [
            ("initialize", {"protocolVersion": "2025-06-18"}),
            ("tools/list", {}),
            ("tools/call", {"name": "document_provider", "arguments": {"action": "describe"}}),
            ("tools/call", {"name": "document_provider", "arguments": {
                "action": "read", "id": "d" * 64, "offset": 0}}),
            ("tools/call", {"name": "docs_read", "arguments": {}}),
        ]
        data = "".join(json.dumps({"jsonrpc": "2.0", "id": i, "method": method,
                                  "params": params}) + "\n"
                       for i, (method, params) in enumerate(requests))
        result = subprocess.run([node, str(PACKAGE / server["command"]), *server["args"]],
                                cwd=PACKAGE, input=data.encode(), capture_output=True, timeout=10, check=True)
        replies = {obj["id"]: obj for obj in map(json.loads, result.stdout.splitlines())}
        self.assertEqual(replies[0]["result"]["serverInfo"]["version"], VERSION)
        tool, = replies[1]["result"]["tools"]
        self.assertEqual(tool["name"], "document_provider")
        self.assertEqual(tool["_meta"]["ui"]["visibility"], ["app"])
        info = json.loads(replies[2]["result"]["content"][0]["text"])
        self.assertEqual(info["name"], "Microsoft Word")
        self.assertEqual(info["version"], 1)
        self.assertIsInstance(info["available"], bool)
        self.assertEqual(json.loads(replies[3]["result"]["content"][0]["text"])["kind"], "unavailable")
        self.assertIn("error", replies[4])

    def test_supported_windows(self):
        self.assertEqual(CATALOG["uiTargets"], ["ide", "agents"])

    def test_discovery_and_read_only_ordered_body(self):
        digest = document(
            self.file,
            """
            <w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>
                <w:r><w:t>项目</w:t></w:r><w:r><w:t>周报</w:t></w:r></w:p>
            <w:tbl><w:tr>
                <w:tc><w:p><w:r><w:t>通过</w:t></w:r></w:p></w:tc>
                <w:tc><w:p><w:r><w:t>42</w:t></w:r></w:p></w:tc>
            </w:tr></w:tbl>
            <w:p><w:del><w:r><w:delText>old</w:delText></w:r></w:del>
                <w:r><w:t>结论</w:t></w:r></w:p>""",
        )
        init, tools, first, last = run_server(
            (
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1"},
                },
            ),
            ("notifications/initialized", {}),
            ("tools/list", {}),
            call(path=self.path, limit=2),
            call(path=self.path, start=3, expected_sha256=digest),
        )
        self.assertEqual(init["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(init["result"]["serverInfo"], {"name": "docs", "version": CATALOG["version"]})
        self.assertEqual(tools["result"]["tools"][0]["name"], "docs_read")
        self.assertEqual(first["id"], 3)
        head = content(first)
        self.assertEqual(head["sha256"], digest)
        self.assertEqual(head["next_start"], 3)
        self.assertEqual(head["blocks"][0]["style"], "Heading1")
        self.assertEqual(head["blocks"][0]["text"], "项目周报")
        self.assertEqual(
            head["blocks"][1], {"table": 1, "row": 1, "text": "通过\t42", "offset": 0}
        )
        tail = content(last)
        self.assertIsNone(tail["next_start"])
        self.assertEqual(tail["blocks"][0]["text"], "结论")
        self.assertTrue(any("revision" in item for item in tail["omissions"]))
        self.assertEqual(hashlib.sha256(self.file.read_bytes()).hexdigest(), digest)

    def test_version_and_long_passage(self):
        old = document(self.file, "<w:p/>")
        text = "记录" * 9000
        digest = document(self.file, f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>")
        stale, unpinned, first, rest = run_server(
            call(path=self.path, start=2, expected_sha256=old),
            call(path=self.path, start=2),
            call(path=self.path),
            call(path=self.path, start=2, expected_sha256=digest),
        )
        self.assertIn("changed", stale["result"]["content"][0]["text"])
        self.assertTrue(unpinned["result"]["isError"])
        self.assertEqual(content(first)["next_start"], 2)
        prefix = content(first)["blocks"][0]["text"]
        suffix = content(rest)["blocks"][0]
        self.assertEqual(suffix["offset"], len(prefix))
        self.assertEqual(prefix + suffix["text"], text)

    def test_invalid_input_does_not_abort_transport(self):
        self.file.write_bytes(b"broken")
        replies = run_server(
            call(path=self.path),
            call(path="relative.docx"),
            call(path=self.path, limit=True),
            call(path=self.path, extra="unsupported"),
            call(path="https://example.org/a.docx"),
            ("ping", {}),
        )
        for reply in replies[:-1]:
            self.assertTrue(reply["result"]["isError"])
        self.assertEqual(replies[-1]["result"], {})

    def test_rejects_unsupported_xml_and_oversize_body(self):
        for data in ["<!DOCTYPE xml><x/>", "<x/>", "x" * (4 * 1024 * 1024 + 1)]:
            with ZipFile(self.file, "w", ZIP_DEFLATED) as archive:
                archive.writestr("[Content_Types].xml", "<Types/>")
                archive.writestr("word/document.xml", data)
            (reply,) = run_server(call(path=self.path))
            self.assertTrue(reply["result"]["isError"])


if __name__ == "__main__":
    unittest.main()
