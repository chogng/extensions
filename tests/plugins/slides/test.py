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
PACKAGE = ROOT / "src/plugins/slides" / VERSION
sys.path.insert(0, str(ROOT / "tests"))
from release import release, server_definition

CATALOG = release(PACKAGE)
EXTRA_READS = ["find_in_file", "read_file_slide", "list_file_objects"] if VERSION in {"0.5.0", "0.5.1", "0.6.0", "0.6.1", "0.6.2", "0.6.3", "0.7.0", "0.8.0"} else []
if VERSION in {"0.6.0", "0.6.1", "0.6.2", "0.6.3", "0.7.0", "0.8.0"}:
    EXTRA_READS += ['outline_file', 'read_file_notes']
if VERSION == "0.8.0":
    EXTRA_READS.insert(-1, "check_file_layout")
LIVE = "document-provider" if VERSION == "0.1.0" else ("powerpoint-live" if VERSION in {"0.4.0", "0.5.0", "0.5.1", "0.6.0", "0.6.1", "0.6.2", "0.6.3", "0.7.0", "0.8.0"} else "powerpoint")
if VERSION == "0.1.0":
    FILE_SERVER = "slides"
    READ, CREATE, EDIT_COPY = "slides_read", "slides_create", "slides_edit_copy"
else:
    FILE_SERVER = "powerpoint-files"
    READ, CREATE, EDIT_COPY = "read_file", "create_presentation", "edit_copy"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


PNG = "iVBORw0KGgoAAAANSUhEUgAAAAIAAAABCAIAAAB7QOjdAAAAD0lEQVR4nGNUzuxgYGAAAAUNARa/vdbBAAAAAElFTkSuQmCC"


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
        desc = server_definition(package, cap)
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
    @unittest.skipUnless(VERSION == "0.8.0", "Layout inspection and arrangement")
    def test_geometry_arrangement_and_image(self):
        from pptx import Presentation
        server = Server(self)
        def box(x,y):
            return dict(type="addShape", slide=1, shape="rectangle", fill="#223344",
                        left=x, top=y, width=100, height=40)
        start = dict(type="addBlankSlide")
        server.tool(CREATE, output=self.path, error=True, operations=[start, box(0,0),
                    dict(type="alignShapes", slide=1, shapeIds=[2,2], edge="top")])
        saved = server.tool(CREATE, output=self.path, operations=[
            start, box(0,0), box(50,10), box(400,10), box(860,500),
            dict(type="rotateShape", slide=1, shapeId=5, degrees=90),
            dict(type="addImage", slide=1, left=200, top=180, width=100, height=100,
                 png=PNG, fit="cover", alt="Example")])
        self.assertEqual([w["kind"] for w in saved["layout_warnings"]], ["overlap","out_of_bounds"])
        check = dict(path=self.path, slide=1, expected_sha256=saved["sha256"])
        report = server.tool("check_file_layout", **check)
        self.assertEqual(report["blocks"][0]["shapeIds"], [2,3])
        self.assertEqual(report["blocks"][1]["shapeId"], 5)
        server.tool("check_file_layout", **{**check, "expected_sha256":"f"*64}, error=True)
        target = self.root / "copy.pptx"
        result = server.tool(EDIT_COPY, path=self.path, expected_sha256=saved["sha256"], output=str(target),
            operations=[dict(type="alignShapes", slide=1, shapeIds=[2,3,4], edge="top"),
                        dict(type="distributeShapes", slide=1, shapeIds=[2,3,4], axis="horizontal"),
                        dict(type="setLayer", slide=1, shapeId=2, position="front"),
                        dict(type="rotateShape", slide=1, shapeId=5, degrees=0)])
        self.assertEqual(result["layout_warnings"], [])
        shapes = Presentation(target).slides[0].shapes
        self.assertEqual(shapes[-1].shape_id, 2)
        self.assertEqual((shapes[0].left.pt, shapes[0].top.pt), (200,0))
        picture = next(s for s in shapes if s.shape_id == 6)
        self.assertAlmostEqual(picture.crop_left, .25)
        self.assertEqual(picture._element.nvPicPr.cNvPr.get("descr"), "Example")


    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.file = self.root / "测试 deck.pptx"
        self.path = str(self.file)
        self.out = self.root / "copy.pptx"

    @unittest.skipUnless(EXTRA_READS, "Object inspection and styling")
    def test_objects_and_shape_styles(self):
        from pptx import Presentation

        fixture(self.file)
        server = Server(self)
        self.assertEqual(server.tool("read_file_slide", path=self.path, slide=2)["blocks"][0]["slide"], 2)
        self.assertEqual(server.tool("find_in_file", path=self.path, query="甲")["blocks"][0]["shapeId"], 5)
        objects = server.tool("list_file_objects", path=self.path)["blocks"]
        self.assertEqual([(b["kind"], b["shapeId"]) for b in objects], [("table", 4)])
        server.tool("read_file_slide", path=self.path, slide=3, error=True)
        server.tool("list_file_objects", path=self.path, include_notes=True, error=True)
        frame = dict(slide=1, left=10, top=20, width=100, height=50)
        target = dict(slide=1, shapeId=2)
        ops = [
            dict(type="addBlankSlide"),
            dict(type="setBackground", slide=1, color="#222222"),
            dict(type="restoreMasterBackground", slide=1),
            dict(type="addShape", **frame, shape="ellipse", fill="#AAAAAA"),
            dict(type="rotateShape", **target, degrees=30),
            dict(type="setShapeFill", **target, color="#123456"),
            dict(type="setShapeLine", **target, weight=3, color="#224488"),
            dict(type="addTable", **frame, rows=[["Heading"]]),
            dict(type="setTableCellFill", slide=1, shapeId=3, row=1, column=1, color="#FEDCBA"),
        ]
        server.tool(CREATE, output=str(self.out), operations=ops)
        slide = Presentation(self.out).slides[0]
        self.assertTrue(slide.follow_master_background)
        shape, table = slide.shapes
        self.assertEqual(shape.rotation, 30)
        self.assertEqual(str(shape.fill.fore_color.rgb), "123456")
        self.assertEqual(shape.line.width.pt, 3)
        self.assertEqual(str(table.table.cell(0, 0).fill.fore_color.rgb), "FEDCBA")

    def test_identity_and_provider(self):
        self.assertEqual(CATALOG["id"], "ash/slides")
        self.assertEqual(CATALOG["developer"], "Ash")
        connector = next(c for c in CATALOG["capabilities"] if c["kind"] == "connector")
        desc = connector.get("declaration") or json.loads((PACKAGE / connector["path"]).read_bytes())
        self.assertEqual(
            desc,
            {
                "schemaVersion": 1,
                "id": "powerpoint" if VERSION == "0.3.0" else "document-provider",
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
            "invalid" if VERSION in {"0.7.0", "0.8.0"} else "unavailable",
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
        self.assertEqual([tool["name"] for tool in tools], [READ, *EXTRA_READS, CREATE, EDIT_COPY])
        if VERSION != "0.1.0":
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

    @unittest.skipUnless(VERSION in {"0.3.0", "0.4.0", "0.5.0", "0.5.1", "0.6.0", "0.6.1", "0.6.2", "0.6.3", "0.7.0", "0.8.0"}, "Layout tools")
    def test_native_objects_and_order(self):
        from pptx import Presentation

        server = Server(self)
        frame = dict(slide=1, left=30, top=130, width=410, height=260)
        chart = dict(type="addChart", **frame, chartType="column", categories=["Q1", "Q2"],
                     series=[dict(label="Sales", values=[120, 150])], title="Sales")
        table = dict(type="addTable", **{**frame, "left": 500},
                     rows=[["Market", "Units"], ["North", "12"]], headerFill="#224455")
        edits = [
            dict(type="addBlankSlide"),
            dict(type="setBackground", slide=1, color="#F2F3F4"),
            dict(type="addShape", slide=1, shape="roundedRectangle", fill="#203060",
                 left=24, top=18, width=895, height=80),
            dict(type="addTextBox", slide=1, text="Report", left=40, top=27, width=860,
                 height=55, color="#FFFFFF", size=28, bold=True, align="center"),
            chart, table,
            dict(type="setNotes", slide=1, text="Private notes"),
            dict(type="addSlide", title="Cover"),
            dict(type="moveSlide", slide=2, position=1),
            dict(type="setSlideHidden", slide=2, hidden=True),
        ]
        created = server.tool(CREATE, output=self.path, operations=edits)
        read = server.tool(READ, path=self.path)
        self.assertEqual((read["width"], read["height"]), (960, 540))
        self.assertNotIn("Private notes", str(read))
        if VERSION in {"0.6.0", "0.6.1", "0.6.2", "0.6.3", "0.7.0", "0.8.0"}:
            outline = server.tool("outline_file", path=self.path)
            self.assertEqual([b["text"] for b in outline["blocks"]], ["Cover", "Report"])
            self.assertTrue(outline["blocks"][1]["hidden"])
            server.tool("read_file_notes", path=self.path, include_notes=False, error=True)
            notes = server.tool("read_file_notes", path=self.path, include_notes=True)
            self.assertEqual([b["text"] for b in notes["blocks"]], ["Private notes"])
        cover, shape, title, graph, header, row = read["blocks"]
        self.assertEqual((cover["text"], shape["geometry"], graph["kind"]), ("Cover", "roundRect", "chart"))
        self.assertEqual((title["background"], row["hidden"], row["slide"]), ("#F2F3F4", True, 2))
        self.assertEqual(header["shapeId"], row["shapeId"])
        args = dict(path=self.path, output=str(self.out), expected_sha256=created["sha256"])
        cell = dict(type="setTableCell", slide=2, shapeId=row["shapeId"], row=2, column=2, text="25")
        move = dict(type="moveShape", **{**frame, "slide": 2, "shapeId": shape["shapeId"], "top": 20, "height": 60})
        for bad in [
            {**chart, "categories": ["Only one"]}, {**chart, "series": [dict(label="=A1", values=[1,2])]},
            {**chart, "chartType": "pie", "series": [dict(label="A", values=[-1, 1])]},
            {**table, "rows": [["x"], []]}, {**cell, "row": 5}, {**move, "left": 950},
            dict(type="moveSlide", slide=1, position=3),
        ]:
            server.tool(EDIT_COPY, error=True, operations=[cell, bad], **args)
            self.assertFalse(self.out.exists())
        picture = dict(type="addImage", slide=2, left=40, top=410, width=200, height=80, png=PNG)
        server.tool(EDIT_COPY, error=True, operations=[{**picture, "png": PNG[:32]}], **args)
        server.tool(EDIT_COPY, operations=[move, cell, picture], **args)
        check = server.tool(READ, path=str(self.out), include_notes=True)
        self.assertEqual(check["blocks"][1]["top"], 20)
        self.assertEqual(check["blocks"][-2]["kind"], "picture")
        self.assertEqual(check["blocks"][-2]["width"], 160)
        self.assertEqual(check["blocks"][-3]["text"], "North\t25")
        self.assertEqual(check["blocks"][-1]["text"], "Private notes")
        deck = Presentation(self.out)
        slide = deck.slides[1]
        self.assertEqual(str(slide.shapes[0].fill.fore_color.rgb), "203060")
        self.assertTrue(slide.shapes[1].text_frame.paragraphs[0].runs[0].font.bold)
        self.assertEqual(tuple(slide.shapes[2].chart.series[0].values), (120, 150))
        self.assertEqual(str(slide.shapes[3].table.cell(0, 0).fill.fore_color.rgb), "224455")
        self.assertEqual(hashlib.sha256(self.file.read_bytes()).hexdigest(), created["sha256"])

    @unittest.skipUnless((PACKAGE / "server/powerpoint.ps1").is_file(), "Archived PowerShell worker only")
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

        if LIVE != "document-provider":
            bound = server.tool("document_provider", action="bind", id=binding["id"])
            self.assertEqual(bound["kind"], "bound")

        def call(action, **kwargs):
            if LIVE != "document-provider" and action in {"read", "apply"}:
                name = "read_presentation"
                if action == "apply":
                    name = {
                        "rotateShape": "rotate_shape", "setShapeFill": "set_shape_fill",
                        "setShapeLine": "set_shape_line", "setBullets": "set_bullets",
                        "setTableCellFill": "set_table_cell_fill", "setShapeOrder": "set_shape_order",
                        "restoreMasterBackground": "restore_master_background",
                        "duplicateSlide": "duplicate_slide",
                        "addBlankSlide": "add_blank_slide", "moveSlide": "move_slide",
                        "setSlideHidden": "set_slide_hidden", "setBackground": "set_background",
                        "addImage": "add_image", "addShape": "add_shape", "moveShape": "move_shape",
                        "addTable": "add_table", "setTableCell": "set_table_cell",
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
        if VERSION in {"0.3.0", "0.4.0", "0.5.0", "0.5.1", "0.6.0", "0.6.1", "0.6.2", "0.6.3", "0.7.0", "0.8.0"}:
            apply("setBackground", dict(slide=1, color="#FEAB01"))
            apply("format", {**target, "align": "right"})
            frame = dict(slide=1, left=20, top=30, width=200, height=90)
            apply("addShape", {**frame, "shape": "ellipse", "fill": "#112233", "line": "#EEAA11"})
            apply("moveShape", {**frame, "left": 40, "shapeId": 14})
            apply("addTable", {**frame, "rows": [["one", "two"], ["three", ""]], "headerFill": "#EEAA11"})
            apply("setTableCell", dict(slide=1, shapeId=15, row=2, column=2, text="four"))
            apply("addImage", {**frame, "png": PNG})
            apply("setSlideHidden", dict(slide=1, hidden=True))
            apply("addBlankSlide", {})
            apply("moveSlide", dict(slide=1, position=2))
            first, last = map(json.loads, snapshot()["content"].splitlines())
            self.assertTrue(last["hidden"])
            self.assertEqual(first["shapeCount"], 0)
            self.assertEqual(last["backgroundBgr"], 0x01ABFE)
            self.assertEqual(last["textShapes"][0]["align"], 3)
            self.assertEqual(last["objects"][2]["width"], 180)
            self.assertEqual(last["objects"][2]["left"], 30)
            self.assertEqual(last["objects"][0]["left"], 40)
            self.assertEqual(last["objects"][0]["fillBgr"], 0x332211)
            self.assertEqual(last["objects"][1]["rows"][1], ["three", "four"])
            apply("moveSlide", dict(slide=2, position=1))
            if EXTRA_READS:
                shape = dict(slide=1, shapeId=14)
                apply("rotateShape", {**shape, "degrees": 360}, "invalid")
                apply("rotateShape", {**shape, "degrees": 30})
                apply("setShapeFill", {**shape, "color": "#1122FF"})
                apply("setShapeLine", {**shape, "color": "#ABCDEF", "weight": 3})
                apply("setBullets", {**target, "enabled": True})
                apply("setTableCellFill", dict(slide=1, shapeId=15, row=1, column=1, color="#234567"))
                apply("restoreMasterBackground", dict(slide=1))
                page = json.loads(snapshot()["content"].splitlines()[0])
                self.assertTrue(page["followMaster"])
                self.assertEqual(page["textShapes"][0]["bullets"], -1)
                self.assertEqual(page["objects"][0]["rotation"], 30)
                self.assertEqual(page["objects"][0]["fillBgr"], 0xFF2211)
                self.assertEqual(page["objects"][0]["weight"], 3)
                self.assertEqual(page["objects"][1]["fillsBgr"][0][0], 0x674523)
                apply("setShapeOrder", {**shape, "order": "front"})
                apply("duplicateSlide", dict(slide=2))
                self.assertEqual(snapshot()["details"]["slideCount"], 3)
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
        self.assertEqual(snapshot()["details"]["shapeCount"], 6 if VERSION in {"0.3.0", "0.4.0", "0.5.0", "0.5.1", "0.6.0", "0.6.1", "0.6.2", "0.6.3", "0.7.0", "0.8.0"} else 3)
        self.assertEqual(call("disconnect")["kind"], "disconnected")
        self.assertEqual(call("read", offset=0)["kind"], "unavailable")


if __name__ == "__main__":
    unittest.main()
