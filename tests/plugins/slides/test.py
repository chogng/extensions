"""Exercise the packaged Slides servers through stdio in an isolated workspace."""

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[3]
VERSION = sys.argv.pop(1)
CATALOG = json.loads((ROOT / f"catalog/plugins/slides/{VERSION}.json").read_bytes())
PACKAGE = ROOT / "src/plugins/slides" / VERSION
LIVE = "document-provider" if VERSION == "0.1.0" else "powerpoint"
if VERSION == "0.1.0":
    FILE_SERVER = "slides"
    READ, CREATE, EDIT_COPY = "slides_read", "slides_create", "slides_edit_copy"
else:
    FILE_SERVER = "powerpoint-files"
    READ, CREATE, EDIT_COPY = "read_file", "create_presentation", "edit_copy"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def fixture(path, text="甲乙", target="slides/slide2.xml"):
    with ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr(
            "ppt/presentation.xml",
            f'<p:presentation xmlns:p="{P}" xmlns:r="{R}"><p:sldIdLst>'
            '<p:sldId id="256" r:id="rId2"/><p:sldId id="257" r:id="rId1"/>'
            "</p:sldIdLst></p:presentation>",
        )
        archive.writestr(
            "ppt/_rels/presentation.xml.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{R}/slide" Target="/ppt/slides/slide1.xml"/>'
            f'<Relationship Id="rId2" Type="{R}/slide" Target="{target}"/></Relationships>',
        )
        for index, body in enumerate(
            (
                '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="4"/></p:nvGraphicFramePr>'
                "<a:graphic><a:graphicData><a:tbl><a:tr><a:tc><a:txBody><a:p><a:r><a:t>Table</a:t>"
                "</a:r></a:p></a:txBody></a:tc></a:tr></a:tbl></a:graphicData></a:graphic></p:graphicFrame>",
                '<p:sp><p:nvSpPr><p:cNvPr id="5"/></p:nvSpPr><p:txBody>'
                f"<a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp>",
            ),
            1,
        ):
            archive.writestr(
                f"ppt/slides/slide{index}.xml",
                f'<p:sld xmlns:p="{P}" xmlns:a="{A}" show="{index - 1}">'
                f"<p:cSld><p:spTree>{body}</p:spTree></p:cSld></p:sld>",
            )


class Server:
    def __init__(self, case, provider=False, package=PACKAGE, isolated=False):
        name = LIVE if provider else FILE_SERVER
        cap = next(
            c for c in CATALOG["capabilities"] if c["kind"] == "mcp" and c["id"] == name
        )
        desc = json.loads((package / cap["path"]).read_bytes())
        cmd = [desc["command"], *desc["args"]]
        if provider:
            cmd.insert(0, "node")
        elif sys.platform == "win32" or isolated:
            cmd[:0] = [sys.executable, "-I", "-B", "-X", "utf8"] + (
                ["-S"] if isolated else []
            )
        self.proc = subprocess.Popen(
            cmd, cwd=package, stdin=subprocess.PIPE, stdout=subprocess.PIPE
        )
        case.addCleanup(self.close)
        self.seq = 0
        info = self.request("initialize", {"protocolVersion": "2025-06-18"})
        if not provider:
            case.assertEqual(info["serverInfo"]["name"], FILE_SERVER)
        case.assertEqual(info["serverInfo"]["version"], VERSION)
        self.proc.stdin.write(
            b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n'
        )

    def close(self):
        self.proc.stdin.close()
        self.proc.stdout.close()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
            raise

    def request(self, method, params):
        self.seq += 1
        message = {"jsonrpc": "2.0", "id": self.seq, "method": method, "params": params}
        self.proc.stdin.write(json.dumps(message).encode() + b"\n")
        self.proc.stdin.flush()
        reply = json.loads(self.proc.stdout.readline())
        assert reply["id"] == self.seq, reply
        return reply["result"]

    def tool(self, tool_name, error=False, **args):
        result = self.request("tools/call", {"name": tool_name, "arguments": args})
        text = result["content"][0]["text"]
        if bool(result.get("isError")) != error:
            raise AssertionError(text)
        return text if error else json.loads(text)


class SlidesTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.file = self.root / "测试 deck.pptx"
        self.path = str(self.file)
        self.out = self.root / "copy.pptx"

    def test_identity_and_provider(self):
        self.assertEqual(CATALOG["id"], "ash/slides")
        self.assertEqual(CATALOG["developer"], "Ash")
        connector = next(c for c in CATALOG["capabilities"] if c["kind"] == "connector")
        desc = json.loads((PACKAGE / connector["path"]).read_bytes())
        self.assertEqual(
            desc,
            {
                "schemaVersion": 1,
                "id": "document-provider",
                "displayName": "Microsoft PowerPoint",
                "authentication": "none",
                "mcpServer": LIVE,
            },
        )
        skill = next(c for c in CATALOG["capabilities"] if c["kind"] == "skill")
        self.assertTrue((PACKAGE / skill["path"] / "SKILL.md").is_file())
        server = Server(self, provider=True)
        tool = server.request("tools/list", {})["tools"][0]
        self.assertEqual(tool["name"], "document_provider")
        self.assertEqual(tool["_meta"]["ui"]["visibility"], ["app"])
        self.assertEqual(
            server.tool("document_provider", action="describe")["name"],
            "Microsoft PowerPoint",
        )
        self.assertEqual(
            server.tool("document_provider", action="read", id="0" * 64, offset=0)[
                "kind"
            ],
            "unavailable",
        )

    def test_order_table_and_versioned_read_without_site_packages(self):
        fixture(self.file)
        server = Server(self, isolated=True)
        tool = server.request("tools/list", {})["tools"][0]
        self.assertEqual(tool["name"], READ)
        result = server.tool(READ, path=self.path, limit=1)
        self.assertEqual(result["slide_count"], 2)
        self.assertEqual(
            result["blocks"],
            [{"slide": 1, "shapeId": 5, "hidden": False, "offset": 0, "text": "甲乙"}],
        )
        self.assertEqual(result["next_start"], 2)
        args = dict(path=self.path, start=2, expected_sha256=result["sha256"])
        second = server.tool(READ, **args)
        self.assertEqual(
            second["blocks"],
            [
                {
                    "slide": 2,
                    "shapeId": 4,
                    "hidden": True,
                    "row": 1,
                    "offset": 0,
                    "text": "Table",
                }
            ],
        )
        self.assertIsNone(second["next_start"])
        fixture(self.file, "different")
        server.tool(READ, error=True, **args)
        server.tool(READ, error=True, path=self.path, start=2)

    def test_read_boundaries(self):
        server = Server(self, isolated=True)
        fixture(self.file, "x" * 16000 + "尾")
        page = server.tool(READ, path=self.path)
        self.assertEqual(page["next_start"], 2)
        next_page = server.tool(
            READ, path=self.path, start=2, expected_sha256=page["sha256"]
        )
        self.assertEqual(next_page["blocks"][0]["offset"], 16000)
        self.assertEqual(next_page["blocks"][0]["text"], "尾")
        for args in (
            {"path": "relative.pptx"},
            {"path": "//host/share/a.pptx"},
            {"path": self.path, "start": True},
            {"path": self.path, "limit": 100},
        ):
            server.tool(READ, error=True, **args)
        fixture(self.file, target="https://example.org/slides/slide1.xml")
        server.tool(READ, error=True, path=self.path)
        fixture(self.file, "<!DOCTYPE bad>")
        server.tool(READ, error=True, path=self.path)
        self.file.write_bytes(b"invalid")
        server.tool(READ, error=True, path=self.path)
        server.proc.stdin.write(b"x" * 140000 + b"\n")
        server.proc.stdin.flush()
        self.assertEqual(
            json.loads(server.proc.stdout.readline())["error"]["code"], -32600
        )
        self.assertEqual(server.request("ping", {}), {})

    def test_create_edit_and_verify_with_pptx(self):
        from pptx import Presentation

        server = Server(self)
        tools = server.request("tools/list", {})["tools"]
        self.assertEqual([tool["name"] for tool in tools], [READ, CREATE, EDIT_COPY])
        if VERSION == "0.2.0":
            for tool in tools:
                self.assertEqual(tool["_meta"]["ash/toolNamespace"], "powerpoint")
        edits = [
            {"type": "addSlide", "title": "Start 中文", "body": "第一行\n第二行"},
            {"type": "addSlide", "title": "End"},
            {
                "type": "addTextBox",
                "slide": 2,
                "text": "2026",
                "left": 50,
                "top": 200,
                "width": 200,
                "height": 50,
            },
        ]
        created = server.tool(CREATE, output=self.path, operations=edits)
        original = self.file.read_bytes()
        self.assertEqual(created["sha256"], hashlib.sha256(original).hexdigest())
        self.assertTrue(created["saved"])
        read = server.tool(READ, path=self.path)
        self.assertEqual(
            [block["text"] for block in read["blocks"]],
            ["Start 中文", "第一行\n第二行", "End", "2026"],
        )
        target = dict(slide=1, shapeId=read["blocks"][0]["shapeId"])
        ops = [
            dict(type="replaceText", **target, target="Start", text="New"),
            dict(
                type="format",
                **target,
                bold=True,
                italic=False,
                size=36,
                color="#112233",
                font="Arial",
            ),
        ]
        args = dict(
            path=self.path, expected_sha256=created["sha256"], output=str(self.out)
        )
        server.tool(CREATE, error=True, output=self.path, operations=edits)
        server.tool(
            EDIT_COPY,
            error=True,
            operations=ops,
            **{**args, "expected_sha256": "f" * 64},
        )
        for op in (
            dict(type="format", **target),
            dict(type="format", **target, size=True),
            {**ops[0], "target": "missing"},
            {**ops[0], "shapeId": 0},
            {**ops[0], "extra": 1},
            {**edits[-1], "width": 2000},
        ):
            server.tool(EDIT_COPY, error=True, operations=[op], **args)
            self.assertFalse(self.out.exists())
        result = server.tool(EDIT_COPY, operations=ops, **args)
        self.assertEqual(
            result["sha256"], hashlib.sha256(self.out.read_bytes()).hexdigest()
        )
        self.assertEqual(
            server.tool(READ, path=str(self.out))["blocks"][0]["text"],
            "New 中文",
        )
        deck = Presentation(self.out)
        self.assertEqual(len(deck.slides), 2)
        run = deck.slides[0].shapes[0].text_frame.paragraphs[0].runs[0]
        self.assertEqual(
            (
                run.font.name,
                run.font.size.pt,
                run.font.bold,
                run.font.italic,
                str(run.font.color.rgb),
            ),
            ("Arial", 36, True, False, "112233"),
        )
        self.assertEqual(self.file.read_bytes(), original)
        server.tool(EDIT_COPY, error=True, operations=ops, **args)

    @unittest.skipUnless(sys.platform == "win32", "Requires Windows PowerShell")
    def test_worker_with_simulated_presentation(self):
        # Replace only the COM lookup in an isolated copy. Never touch a running app.
        package = self.root / "package"
        shutil.copytree(PACKAGE, package)
        worker = package / "server/powerpoint.ps1"
        lookup = "$app = [Runtime.InteropServices.Marshal]::GetActiveObject('PowerPoint.Application')"
        source = worker.read_text(encoding="utf8")
        self.assertEqual(source.count(lookup), 1)
        fake = Path(__file__).with_name("fake.ps1").read_text(encoding="utf8")
        source = source.replace(lookup, fake)
        self.assertNotIn("GetActiveObject", source)
        worker.write_text(source, encoding="utf8")
        state = package / "mock-state.txt"
        state.write_text("open")
        server = Server(self, provider=True, package=package)
        binding = server.tool("document_provider", action="connect")
        self.assertEqual(binding["name"], "Mock.pptx")

        if LIVE == "powerpoint":
            bound = server.tool("document_provider", action="bind", id=binding["id"])
            self.assertEqual(bound["kind"], "bound")

        def call(action, **kwargs):
            if LIVE == "powerpoint" and action in {"read", "apply"}:
                name = "read_presentation"
                if action == "apply":
                    name = {
                        "format": "format_text", "addSlide": "add_slide",
                        "addTextBox": "add_text_box", "replaceText": "replace_text",
                    }[kwargs.pop("name")]
                    kwargs.update(kwargs.pop("input"))
                reply = server.request("tools/call", {
                    "name": name, "arguments": kwargs, "_meta": {"ash/document": binding["id"]},
                })
                return json.loads(reply["content"][0]["text"])
            return server.tool(
                "document_provider", action=action, id=binding["id"], **kwargs
            )

        def snapshot():
            result = call("read", offset=0)
            self.assertEqual(result["kind"], "text")
            return result

        def apply(name, data, expected="applied"):
            revision = snapshot()["revision"]
            reply = call("apply", revision=revision, name=name, input=data)
            self.assertEqual(reply["kind"], expected)
            if expected == "applied":
                self.assertFalse(reply["saved"])
                self.assertEqual(
                    call("apply", revision=revision, name=name, input=data)["kind"],
                    "conflict",
                )

        self.assertEqual(snapshot()["details"]["slideCount"], 0)
        apply("addSlide", {"title": "初始", "body": "第一行\n第二行"})
        entry = json.loads(snapshot()["content"])
        self.assertEqual(entry["textShapes"][1]["text"], "第一行\r第二行")
        target = {"slide": 1, "shapeId": entry["textShapes"][0]["shapeId"]}
        apply("format", {**target, "bold": "no"}, "invalid")
        apply("format", {**target, "bold": True, "path": "x"}, "invalid")
        apply(
            "format",
            {
                **target,
                "bold": True,
                "italic": False,
                "size": 24,
                "font": "Arial",
                "color": "#123456",
            },
        )
        title = json.loads(snapshot()["content"])["textShapes"][0]
        self.assertEqual(
            (title["font"], title["bold"], title["size"], title["colorBgr"]),
            ("Arial", -1, 24, 0x563412),
        )
        apply("replaceText", {**target, "target": "初始", "text": "New"})
        self.assertEqual(
            json.loads(snapshot()["content"])["textShapes"][0]["text"], "New"
        )
        box = {
            "slide": 1,
            "text": "Box",
            "left": 1,
            "top": 1,
            "width": 100,
            "height": 50,
        }
        apply("addTextBox", {**box, "height": 600}, "invalid")
        apply("addTextBox", box)
        self.assertEqual(snapshot()["details"]["shapeCount"], 3)
        revision = snapshot()["revision"]
        state.write_text("changed")
        self.assertEqual(
            call("apply", revision=revision, name="addTextBox", input=box)["kind"],
            "conflict",
        )
        state.write_text("read-only")
        apply("addTextBox", box, "protected")
        state.write_text("switched")
        apply("addTextBox", box, "inactive")
        self.assertEqual(snapshot()["details"]["shapeCount"], 3)
        self.assertEqual(call("disconnect")["kind"], "disconnected")
        self.assertEqual(call("read", offset=0)["kind"], "unavailable")


if __name__ == "__main__":
    unittest.main()
