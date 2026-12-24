"""Exercise the versioned Docs payload as a stdio client without importing it."""

import hashlib
import importlib.util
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
PACKAGE = ROOT / "src/plugins/docs" / VERSION
sys.path.insert(0, str(ROOT / "tests"))
from release import release, server_definition

CATALOG = release(PACKAGE)
EXTRA_READS = ["find_in_file", "list_file_headings", "read_file_table"] if VERSION in {"0.10.0", "0.10.1", "0.11.0", "0.12.0", "0.12.1", "0.12.2", "0.12.3", "0.13.0", "0.14.0"} else []
if VERSION in {"0.11.0", "0.12.0", "0.12.1", "0.12.2", "0.12.3", "0.13.0", "0.14.0"}:
    EXTRA_READS += ['list_file_tables', 'read_file_section']
if VERSION in {"0.12.0", "0.12.1", "0.12.2", "0.12.3", "0.13.0", "0.14.0"}:
    STATUS = "file_status" if VERSION in {"0.13.0", "0.14.0"} else "document_status"
    EXTRA_READS.append(STATUS)
if VERSION in {"0.1.0", "0.2.0", "0.3.0", "0.4.0", "0.5.0", "0.5.1", "0.6.0"}:
    FILE_SERVER = "docs"
    READ, CREATE, EDIT_COPY = "docs_read", "docs_create", "docs_edit_copy"
else:
    FILE_SERVER = "word-files"
    READ, CREATE, EDIT_COPY = "read_file", "create_document", "edit_copy"
# The immutable 0.4.0 submission repackaged both 0.3.0 servers unchanged.
SERVER_VERSION = "0.3.0" if VERSION == "0.4.0" else VERSION
LIVE = "word-live" if VERSION in {"0.9.0", "0.10.0", "0.10.1", "0.11.0", "0.12.0", "0.12.1", "0.12.2", "0.12.3", "0.13.0", "0.14.0"} else "word"
ADVANCED = VERSION not in {"0.1.0", "0.2.0", "0.3.0", "0.4.0"}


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
    return "tools/call", {"name": READ, "arguments": arguments}


def run_server(*requests):
    entry = next(
        c for c in CATALOG["capabilities"] if c["kind"] == "mcp" and c["id"] == FILE_SERVER
    )
    server = server_definition(PACKAGE, entry)
    command = [str(PACKAGE / server["command"]), *server["args"]]
    if sys.platform == "win32" or ADVANCED:
        command[:0] = [sys.executable, "-I", "-B", "-X", "utf8"]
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
    @unittest.skipUnless(VERSION == "0.14.0", "Saved page layout and image operations")
    def test_image_layout_and_caption(self):
        import base64
        import io
        from PIL import Image
        from docx import Document
        from docx.enum.section import WD_ORIENT

        stream = io.BytesIO()
        Image.new("RGB", (80, 40), "red").save(stream, "PNG")
        png = base64.b64encode(stream.getvalue()).decode()
        def create(*ops):
            return "tools/call", {"name": CREATE, "arguments": {"output": self.path, "operations": ops}}

        layout = dict(type="setPageLayout", section=1, paper="A4", orientation="landscape",
                      top=48, bottom=48, left=60, right=60)
        image = dict(type="insertImage", png=png, width=200, alt="红色示例", caption="图一")
        bad, margins, ok = run_server(
            create({**image, "png": "iVBORw0KGgoAAAAA"}),
            create({**layout, "top": 360, "bottom": 360}),
            create(layout, dict(type="append", text="Overview"), dict(type="append", text="Next"),
                   dict(type="formatParagraph", target="Overview", lineSpacingPercent=150, rightIndent=12),
                   dict(type="setPagination", target="Overview", widowControl=True),
                   {**image, "after": "Overview"}, dict(type="pageBreak"),
                   dict(type="appendList", style="bullet", items=["One", "Two"])))
        self.assertTrue(bad["result"]["isError"])
        self.assertTrue(margins["result"]["isError"])
        self.assertTrue(content(ok)["saved"])
        doc = Document(self.path)
        self.assertEqual(doc.sections[0].orientation, WD_ORIENT.LANDSCAPE)
        self.assertEqual(doc.sections[0].left_margin.pt, 60)
        self.assertEqual(doc.paragraphs[0].paragraph_format.line_spacing, 1.5)
        self.assertTrue(doc.paragraphs[0].paragraph_format.widow_control)
        self.assertEqual([p.text for p in doc.paragraphs[:4]], ["Overview", "", "图一", "Next"])
        self.assertEqual(doc.inline_shapes[0].height.pt, 100)
        self.assertEqual(doc.inline_shapes[0]._inline.docPr.get("descr"), "红色示例")
        self.assertEqual(doc.paragraphs[-1].style.name, "List Bullet")
        self.assertTrue(doc.paragraphs[4]._p.xpath(".//w:br"))


    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "项目 周报.docx"
        self.path = str(self.file)

    @unittest.skipUnless(VERSION in {"0.11.0", "0.12.0", "0.12.1", "0.12.2", "0.12.3", "0.13.0", "0.14.0"}, "Section navigation")
    def test_section_boundaries(self):
        def heading(level, title):
            return (
                f'<w:p><w:pPr><w:pStyle w:val="Heading{level}"/></w:pPr>'
                f'<w:r><w:t>{title}</w:t></w:r></w:p>'
            )

        digest = document(self.file, heading(1, "甲") + heading(2, "乙") + heading(1, "丙"))

        def section(**fields):
            return "tools/call", {
                "name": "read_file_section",
                "arguments": dict(path=self.path, paragraph=1, **fields),
            }

        first, last, stale = run_server(
            section(limit=1),
            section(start=2, expected_sha256=digest),
            section(start=2, expected_sha256="0" * 64),
        )
        self.assertEqual(content(first)["next_start"], 2)
        self.assertEqual([b["text"] for b in content(last)["blocks"]], ["乙"])
        self.assertIsNone(content(last)["next_start"])
        self.assertTrue(stale["result"]["isError"])

    @unittest.skipUnless(EXTRA_READS, "Paragraph and table tools")
    def test_layout_and_filtered_reads(self):
        from docx import Document
        from docx.oxml.ns import qn

        def request(name, **args):
            return "tools/call", {"name": name, "arguments": args}

        ops = [
            dict(type="append", text="报告", level=1),
            dict(type="insertParagraph", target="报告", position="after", text="报告正文"),
            dict(type="formatParagraph", target="正文", align="center", spaceAfter=12),
            dict(type="setPagination", target="正文", keepTogether=True, keepWithNext=False),
            dict(type="highlightText", target="正文", color="yellow"),
            dict(type="insertTable", rows=[["A", "B"], ["1", "2"]]),
            dict(type="setTableHeader", table=1, enabled=True),
            dict(type="shadeCell", table=1, row=2, column=1, color="#CCDDFF"),
        ]
        created, first, headings, table, invalid = run_server(
            request(CREATE, output=self.path, operations=ops),
            request("find_in_file", path=self.path, query="报告", limit=1),
            request("list_file_headings", path=self.path),
            request("read_file_table", path=self.path, table=1),
            request("read_file_table", path=self.path, table=True),
        )
        if VERSION in {"0.11.0", "0.12.0", "0.12.1", "0.12.2", "0.12.3", "0.13.0", "0.14.0"}:
            tables, section, bad = run_server(
                request("list_file_tables", path=self.path),
                request("read_file_section", path=self.path, paragraph=1),
                request("read_file_section", path=self.path, paragraph=2),
            )
            self.assertEqual(content(tables)["blocks"][0]["rows"], 2)
            self.assertEqual(content(section)["blocks"][-1]["text"], "1\t2")
            self.assertTrue(bad["result"]["isError"])
        digest = content(created)["sha256"]
        self.assertEqual(content(first)["next_start"], 2)
        self.assertEqual([b["text"] for b in content(headings)["blocks"]], ["报告"])
        self.assertEqual(content(table)["blocks"][1]["text"], "1\t2")
        self.assertTrue(invalid["result"]["isError"])
        second, stale = run_server(*[
            request("find_in_file", path=self.path, query="报告", start=2, expected_sha256=sha)
            for sha in (digest, "0" * 64)
        ])
        self.assertEqual(content(second)["blocks"][0]["paragraph"], 2)
        self.assertTrue(stale["result"]["isError"])
        doc = Document(self.path)
        p = doc.paragraphs[1]
        self.assertEqual(p.alignment, 1)
        self.assertEqual(p.paragraph_format.space_after.pt, 12)
        self.assertTrue(p.paragraph_format.keep_together)
        self.assertEqual(p.runs[-1].font.highlight_color, 7)
        self.assertEqual(doc.tables[0]._tbl.xpath(".//w:tblHeader")[0].get(qn("w:val")), "1")
        shade = doc.tables[0].cell(1, 0)._tc.xpath("./w:tcPr/w:shd")[0]
        self.assertEqual(shade.get(qn("w:fill")), "CCDDFF")

    @unittest.skipUnless(VERSION in {"0.12.0", "0.12.1", "0.12.2", "0.12.3", "0.13.0", "0.14.0"} and importlib.util.find_spec("docx"), "In-place editing")
    def test_edit_closed_document_by_path_and_reject_stale_revision(self):
        from docx import Document

        def request(name, **args):
            return "tools/call", {"name": name, "arguments": args}

        doc = Document()
        doc.add_paragraph("项目进度：待确认")
        doc.save(self.path)
        missing = str(self.file.with_name("另一份.docx"))
        status, first = run_server(
            request(STATUS, documents=[self.path, missing, self.file.name]),
            call(path=self.path),
        )
        self.assertEqual([item["state"] for item in content(status)["documents"]],
                         ["file", "missing", "needs_path"])
        edit = request("edit_file", path=self.path, expected_sha256=content(first)["sha256"],
                       operations=[{"type": "replace", "target": "待确认", "text": "已确认"}])
        if VERSION in {"0.13.0", "0.14.0"} and sys.platform == "win32":
            with self.file.open("rb"):
                blocked, = run_server(edit)
                self.assertTrue(blocked["result"]["isError"])
            self.assertEqual(Document(self.path).paragraphs[0].text, "项目进度：待确认")
        saved, stale, last = run_server(edit, edit, call(path=self.path))
        self.assertTrue(content(saved)["saved"])
        self.assertTrue(stale["result"]["isError"])
        self.assertEqual(content(saved)["sha256"], content(last)["sha256"])
        self.assertEqual(Document(self.path).paragraphs[0].text, "项目进度：已确认")
        self.assertEqual(list(self.file.parent.iterdir()), [self.file])

    def test_docs_identity_and_editor_connector(self):
        if VERSION == "0.4.0":
            for filename in ("docs.py", "provider.cjs", "word.ps1"):
                self.assertEqual(
                    (PACKAGE / "server" / filename).read_text(encoding="utf8"),
                    (PACKAGE.parent / "0.3.0" / "server" / filename).read_text(
                        encoding="utf8"
                    ),
                )
        publisher = (
            "marketplace"
            if VERSION in {"0.1.0", "0.2.0", "0.3.0", "0.4.0", "0.5.0"}
            else "ash"
        )
        self.assertEqual(CATALOG["id"], f"{publisher}/docs")
        self.assertEqual(CATALOG["version"], VERSION)
        entry = next(c for c in CATALOG["capabilities"] if c["kind"] == "connector")
        connector = entry.get("declaration") or json.loads((PACKAGE / entry["path"]).read_bytes())
        legacy = VERSION == "0.1.0"
        provider = VERSION not in {"0.1.0", "0.2.0"}
        expected = (
            ("word" if VERSION == "0.8.0" else "document-provider")
            if provider
            else ("local-docx" if legacy else "word-app")
        )
        self.assertEqual(entry["id"], expected)
        self.assertEqual(
            connector,
            {
                "schemaVersion": 1,
                "id": entry["id"],
                "displayName": "Local Word document" if legacy else "Microsoft Word",
                "authentication": "none",
                **({"mcpServer": LIVE if FILE_SERVER == "word-files" else expected} if provider else {}),
            },
        )
        skill = next(c for c in CATALOG["capabilities"] if c["kind"] == "skill")
        name = "word" if VERSION in {"0.8.0", "0.9.0", "0.10.0", "0.10.1", "0.11.0", "0.12.0", "0.12.1", "0.12.2", "0.12.3", "0.13.0", "0.14.0"} else "docs"
        self.assertEqual(skill["id"], name)
        skill_dir = PACKAGE / skill["path"]
        self.assertEqual(skill_dir.name, name)
        frontmatter = (skill_dir / "SKILL.md").read_text(encoding="utf8").split("---", 2)[1]
        self.assertIn(f"name: {name}", frontmatter.splitlines())
        if name == "word":
            self.assertTrue((skill_dir / "references/word.md").is_file())

    @unittest.skipIf(VERSION in {"0.1.0", "0.2.0"}, "Before the packaged provider")
    def test_connection_is_app_only_and_never_reads_an_unknown_binding(self):
        capability = next(
            c
            for c in CATALOG["capabilities"]
            if c["kind"] == "mcp" and c["id"] == (LIVE if FILE_SERVER == "word-files" else "document-provider")
        )
        server = server_definition(PACKAGE, capability)
        self.assertEqual(server["transport"], "stdio")
        self.assertEqual((PACKAGE / "server/word.ps1").is_file(), VERSION not in {"0.13.0", "0.14.0"})
        node = shutil.which("node")
        self.assertIsNotNone(node, "Node.js is required to test the app-only provider")
        requests = [
            ("initialize", {"protocolVersion": "2025-06-18"}),
            ("tools/list", {}),
            (
                "tools/call",
                {"name": "document_provider", "arguments": {"action": "describe"}},
            ),
            (
                "tools/call",
                {
                    "name": "document_provider",
                    "arguments": (
                        {"action": "bind", "id": "d" * 64}
                        if VERSION in {"0.13.0", "0.14.0"}
                        else {"action": "read", "id": "d" * 64, "offset": 0}
                    ),
                },
            ),
            ("tools/call", {"name": "unknown_tool", "arguments": {}}),
        ]
        data = "".join(
            json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params})
            + "\n"
            for i, (method, params) in enumerate(requests)
        )
        result = subprocess.run(
            [node, str(PACKAGE / server["command"]), *server["args"]],
            cwd=PACKAGE,
            input=data.encode(),
            capture_output=True,
            timeout=10,
            check=True,
        )
        replies = {
            obj["id"]: obj for obj in map(json.loads, result.stdout.splitlines())
        }
        self.assertEqual(replies[0]["result"]["serverInfo"]["version"], SERVER_VERSION)
        tool = replies[1]["result"]["tools"][0]
        self.assertEqual(tool["name"], "document_provider")
        self.assertEqual(tool["_meta"]["ui"]["visibility"], ["app"])
        if FILE_SERVER == "word-files":
            names = {entry["name"] for entry in replies[1]["result"]["tools"]}
            self.assertTrue({"accept_revision", "format_text", "read_document"} <= names)
        elif ADVANCED:
            properties = tool["inputSchema"]["properties"]
            self.assertIn("apply", properties["action"]["enum"])
            self.assertIn("acceptRevision", properties["name"]["enum"])
            self.assertNotIn("path", properties)
        info = json.loads(replies[2]["result"]["content"][0]["text"])
        self.assertEqual(info["name"], "Microsoft Word")
        self.assertEqual(info["version"], 1)
        self.assertIsInstance(info["available"], bool)
        if VERSION in {"0.13.0", "0.14.0"}:
            self.assertFalse(info["available"])
            self.assertEqual(result.stderr, b"")
            config = json.loads((PACKAGE / "mcp.json").read_bytes())["mcpServers"]
            self.assertNotIn("extensions", config["word-files"])
            access = config[LIVE]["extensions"]["io.github.chogng.ash"]["desktopAccess"]
            self.assertEqual(access, {
                "application": "Word.Application", "modules": ["operations.cjs", "word-live.cjs", "word-desktop.cjs"],
            })
            entry = PACKAGE / server["command"]
            for module in [entry, *(entry.parent / name for name in access["modules"])]:
                self.assertNotIn("child_process", module.read_text(encoding="utf8"))
        self.assertEqual(
            json.loads(replies[3]["result"]["content"][0]["text"])["kind"],
            "unavailable",
        )
        self.assertIn("error", replies[4])

    def test_supported_windows(self):
        self.assertEqual(CATALOG["uiTargets"], ["agents"] if VERSION in {"0.10.1", "0.11.0", "0.12.0", "0.12.1", "0.12.2", "0.12.3", "0.13.0", "0.14.0"} else ["ide", "agents"])

    @unittest.skipUnless(VERSION == "0.6.0" or FILE_SERVER == "word-files", "Managed runtime release")
    def test_managed_runtime_locks(self):
        self.assertEqual(CATALOG["developer"], "Ash")
        if "type" not in CATALOG and "servers" not in CATALOG:
            dates = {"0.12.0": "2026-12-14", "0.12.1": "2026-12-14"}
            self.assertEqual(CATALOG["updatedAt"], dates.get(VERSION, "2026-12-13"))

        def runtime(name):
            if "servers" in CATALOG:
                server = CATALOG["servers"][name]
                return server.get("runtime") or server["mcp_runtimes"]
            if "mcpRuntimes" in CATALOG:
                return CATALOG["mcpRuntimes"][name]
            return json.loads((PACKAGE / f"mcp/{name}.json").read_bytes())["runtime"]

        provider = runtime(LIVE if FILE_SERVER == "word-files" else "document-provider")
        self.assertEqual(provider, {"type": "node", "version": ">=20", "dependencies": []})
        lock = runtime(FILE_SERVER)
        self.assertEqual(lock["type"], "python")
        self.assertEqual(lock["version"], "~3.13.0")
        self.assertEqual(
            {dep["name"]: dep["version"] for dep in lock["dependencies"]},
            {"python-docx": "1.2.0", "typing-extensions": "4.16.0", "lxml": "6.2.1", **({"pillow":"12.3.0"} if VERSION=="0.14.0" else {})},
        )
        for dep in lock["dependencies"]:
            targets = {artifact["target"] for artifact in dep["artifacts"]}
            if dep["name"] in {"lxml","pillow"}:
                self.assertEqual(len(targets), 8)
                self.assertIn("x86_64-pc-windows-msvc", targets)
                for artifact in dep["artifacts"]:
                    self.assertIn("-cp313-cp313-", artifact["wheel"])
            else:
                self.assertEqual(targets, {"any"})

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
        self.assertEqual(
            init["result"]["serverInfo"], {"name": FILE_SERVER, "version": SERVER_VERSION}
        )
        self.assertEqual(tools["result"]["tools"][0]["name"], READ)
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

    @unittest.skipUnless(ADVANCED, "Before independent DOCX writing")
    def test_isolated_reader_without_python_packages(self):
        capability = next(c for c in CATALOG["capabilities"] if c["kind"] == "mcp" and c["id"] == FILE_SERVER)
        entry = server_definition(PACKAGE, capability)["command"]
        document(self.file, "<w:p/>")
        requests = [
            {"jsonrpc": "2.0", "id": i, "method": method, "params": params}
            for i, (method, params) in enumerate(
                [("tools/list", {}), call(path=self.path)]
            )
        ]
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(PACKAGE / entry)],
            input="".join(json.dumps(req) + "\n" for req in requests).encode(),
            capture_output=True,
            check=True,
            timeout=10,
        )
        tools, read = map(json.loads, result.stdout.splitlines())
        self.assertEqual([t["name"] for t in tools["result"]["tools"]], [READ, *EXTRA_READS])
        self.assertEqual(content(read)["blocks"][0]["paragraph"], 1)

    @unittest.skipUnless(
        ADVANCED and importlib.util.find_spec("docx"),
        "Requires the DOCX writer runtime",
    )
    def test_create_edit_copy_and_preserve_original(self):
        from docx import Document

        def write(name, **args):
            return "tools/call", {"name": name, "arguments": args}

        tools, created = run_server(
            ("tools/list", {}),
            write(
                CREATE,
                output=self.path,
                operations=[
                    {"type": "append", "text": "项目周报", "level": 1},
                    {"type": "append", "text": "Before review after"},
                    {
                        "type": "format",
                        "target": "review",
                        "bold": True,
                        "size": 14,
                        "color": "#336699",
                    },
                    {"type": "insertTable", "rows": [["名称", "数量"], ["任务", "42"]]},
                    {"type": "header", "section": 1, "text": "Internal"},
                ],
            ),
        )
        self.assertEqual(
            [t["name"] for t in tools["result"]["tools"]],
            [READ, *EXTRA_READS, CREATE, EDIT_COPY] + (["edit_file"] if VERSION in {"0.12.0", "0.12.1", "0.12.2", "0.12.3", "0.13.0", "0.14.0"} else []),
        )
        if FILE_SERVER == "word-files":
            for tool in tools["result"]["tools"]:
                self.assertEqual(tool["_meta"]["ash/toolNamespace"], "word")
        digest = content(created)["sha256"]
        source = self.file.read_bytes()
        self.assertEqual(hashlib.sha256(source).hexdigest(), digest)
        output = self.file.with_name("修改副本.docx")

        def revise(ops, sha=digest):
            return write(
                EDIT_COPY,
                path=self.path,
                output=str(output),
                expected_sha256=sha,
                operations=ops,
            )

        replace = {"type": "replace", "target": "review", "text": "approved"}
        for request in [
            revise([replace], "0" * 64),
            revise(
                [
                    replace,
                    {
                        "type": "setCell",
                        "table": 1,
                        "row": 1,
                        "column": 9,
                        "text": "bad",
                    },
                ]
            ),
            revise([{"type": "format", "target": "review", "bold": 1}]),
            revise([{"type": "insertTable", "rows": [["A"], ["B", "C"]]}]),
            revise([{"type": "replace", "target": "e", "text": "ambiguous"}]),
        ]:
            self.assertTrue(run_server(request)[0]["result"]["isError"])
            self.assertFalse(output.exists())
        change = revise(
            [
                replace,
                {"type": "setCell", "table": 1, "row": 2, "column": 2, "text": "43"},
                {"type": "footer", "section": 1, "text": "Draft"},
                {"type": "comment", "target": "approved", "text": "确认"},
            ]
        )
        done, duplicate, reread = run_server(change, change, call(path=str(output)))
        self.assertTrue(duplicate["result"]["isError"])
        self.assertEqual(content(done)["sha256"], content(reread)["sha256"])
        self.assertEqual(self.file.read_bytes(), source)
        doc = Document(output)
        self.assertEqual(doc.paragraphs[0].style.name, "Heading 1")
        self.assertEqual(doc.paragraphs[1].text, "Before approved after")
        marked = next(r for r in doc.paragraphs[1].runs if r.text == "approved")
        self.assertTrue(marked.bold)
        self.assertEqual(str(marked.font.color.rgb), "336699")
        self.assertEqual(doc.tables[0].cell(1, 1).text, "43")
        self.assertEqual(doc.sections[0].header.paragraphs[0].text, "Internal")
        self.assertEqual(doc.sections[0].footer.paragraphs[0].text, "Draft")
        self.assertEqual(list(doc.comments)[0].text, "确认")


if __name__ == "__main__":
    unittest.main()
