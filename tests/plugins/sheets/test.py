"""Exercise the packaged Sheets servers through stdio in an isolated workspace."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[3]
VERSION = sys.argv.pop(1)
PACKAGE = ROOT / "src/plugins/sheets" / VERSION
sys.path.insert(0, str(ROOT / "tests"))
from release import release, server_definition

CATALOG = release(PACKAGE)
EXTRA_READS = ["find_in_file", "list_file_formulas", "summarize_file_range"] if VERSION in {"0.5.0", "0.5.1", "0.6.0", "0.6.1", "0.6.2", "0.6.3", "0.7.0", "0.8.0"} else []
if VERSION in {"0.6.0", "0.6.1", "0.6.2", "0.6.3", "0.7.0", "0.8.0"}:
    EXTRA_READS += ['find_file_duplicates', 'list_file_errors']
if VERSION == "0.1.0":
    FILE_SERVER = "sheets"
    READ, CREATE, EDIT_COPY = "sheets_read", "sheets_create", "sheets_edit_copy"
else:
    FILE_SERVER = "excel-files"
    READ, CREATE, EDIT_COPY = "read_file", "create_workbook", "edit_copy"
W = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def fixture(path, text="销售额", target="worksheets/sheet1.xml"):
    with ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{W}" xmlns:r="{R}"><sheets>'
            '<sheet name="Private" state="hidden" r:id="s2"/>'
            '<sheet name="Report" r:id="s1"/></sheets></workbook>',
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="s1" Type="{R}/worksheet" Target="{target}"/>'
            f'<Relationship Id="s2" Type="{R}/worksheet" Target="/xl/worksheets/sheet2.xml"/>'
            "</Relationships>",
        )
        archive.writestr(
            "xl/sharedStrings.xml",
            f'<sst xmlns="{W}"><si><r><t>{text}</t></r><r><t>!</t></r></si></sst>',
        )
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            f'<worksheet xmlns="{W}"><sheetData><row r="1">'
            '<c r="A1" t="s"><v>0</v></c><c r="B1"><v>11</v></c>'
            '<c r="C1"><f>B1+1</f><v>12</v></c><c r="D1" t="b"><v>1</v></c>'
            "</row></sheetData></worksheet>",
        )
        archive.writestr(
            "xl/worksheets/sheet2.xml",
            f'<worksheet xmlns="{W}"><sheetData><row r="2">'
            '<c r="B2" t="inlineStr"><is><t>Office</t></is></c>'
            "</row></sheetData></worksheet>",
        )


class Server:
    def __init__(self, case, isolated=False):
        name = FILE_SERVER
        cap = next(
            c for c in CATALOG["capabilities"] if c["kind"] == "mcp" and c["id"] == name
        )
        desc = server_definition(PACKAGE, cap)
        cmd = [desc["command"], *desc["args"]]
        if sys.platform == "win32" or isolated:
            cmd[:0] = [sys.executable, "-I", "-B", "-X", "utf8"] + (
                ["-S"] if isolated else []
            )
        self.proc = subprocess.Popen(
            cmd, cwd=PACKAGE, stdin=subprocess.PIPE, stdout=subprocess.PIPE
        )
        case.addCleanup(self.close)
        self.seq = 0
        info = self.request("initialize", {"protocolVersion": "2025-06-18"})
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


class SheetsTests(unittest.TestCase):
    @unittest.skipUnless(VERSION == "0.8.0", "Formula caches and chart rules")
    def test_calculation_rules_and_charts(self):
        from openpyxl import load_workbook
        server = Server(self)
        sheet = "Data"
        start = dict(type="addSheet", sheet=sheet)
        recalc = dict(type="recalculate")
        chart = dict(type="addChart", sheet=sheet, range="A1:B3", chartType="column", title="Revenue", anchor="E2")
        validation = dict(type="validateList", sheet=sheet, range="A2:A3", items=["Jan", "Feb"])
        for bad in [
            {**chart, "anchor": "E2:E4"}, {**chart, "range": "A1:A3"},
            {**validation, "items": ['A",B']}, {**validation, "items": ["x"*256]},
            *[dict(type="setFormula", sheet=sheet, range="B1", formula=f)
              for f in ["=1/0", "=B1", "=SUM(A1:A999999)", "=UNKNOWN(2)"]]
        ]:
            server.tool(CREATE, error=True, output=self.path, operations=[start, bad, recalc])
            self.assertFalse(self.file.exists())
        ops = [start, dict(type="setValues", sheet=sheet, range="A1:B3",
                           values=[["Month","Value"],["Jan",10],["Feb",20]]),
               dict(type="setFormulas", sheet=sheet, range="C1:C6",
                    formulas=[["=C2+2*3"],["=SUM(B2:B3)"],["=ROUND(-1.25,1)"],
                              ["=AVERAGE(B2:B3)+COUNT(A1:B3)"],["=MAX(B2:B3)-MIN(B2:B3)"],["=(2+3)^2*50%"]]),
               chart, validation, dict(type="validateNumber", sheet=sheet, range="B2:B3", minimum=0, maximum=50),
               dict(type="conditionalFormat", sheet=sheet, range="B2:B3", operator="greaterThan", threshold=15, fill="#AA22DD"),
               recalc]
        saved = server.tool(CREATE, output=self.path, operations=ops)
        self.assertTrue(saved["recalculated"])
        refreshed = self.root / "refresh.xlsx"
        server.tool(EDIT_COPY, path=self.path, expected_sha256=saved["sha256"], output=str(refreshed),
                    error=True, operations=[validation])
        self.assertFalse(refreshed.exists())
        server.tool(EDIT_COPY, path=self.path, expected_sha256=saved["sha256"], output=str(refreshed),
                    operations=[recalc])
        rows = server.tool("list_file_formulas", path=str(refreshed), sheet=sheet, range="C1:C1")
        self.assertEqual(rows["cells"][0]["value"], 36)
        book = load_workbook(self.file)
        self.assertEqual(book.active["C1"].value, "=C2+2*3")
        self.assertEqual(len(book.active._charts), 1)
        self.assertEqual(len(book.active.conditional_formatting), 1)
        self.assertEqual([v.type for v in book.active.data_validations.dataValidation], ["list","decimal"])
        cached = load_workbook(self.file, data_only=True).active
        self.assertEqual([cached[f"C{i}"].value for i in range(1,7)], [36,30,-1.3,17,10,12.5])
        target = self.root / "copy.xlsx"
        server.tool(EDIT_COPY, path=self.path, expected_sha256=saved["sha256"], output=str(target),
                    operations=[dict(type="setValues", sheet=sheet, range="B2", values=[[12]]), recalc])
        self.assertEqual(load_workbook(target, data_only=True).active["C1"].value, 38)
        self.assertEqual(hashlib.sha256(self.file.read_bytes()).hexdigest(), saved["sha256"])


    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.file = self.root / "测试 book.xlsx"
        self.path = str(self.file)
        self.out = self.root / "copy.xlsx"

    @unittest.skipUnless(EXTRA_READS, "Analysis and layout tools")
    def test_analysis_and_layout(self):
        from openpyxl import load_workbook

        fixture(self.file)
        server = Server(self)
        summary = server.tool("summarize_file_range", path=self.path)
        self.assertEqual((summary["numbers"], summary["sum"], summary["formulas"]), (2, 23, 1))
        self.assertEqual(server.tool("summarize_file_range", path=self.path, range="A1")["average"], None)
        self.assertEqual(server.tool("list_file_formulas", path=self.path)["cells"][0]["formula"], "=B1+1")
        self.assertEqual(server.tool("find_in_file", path=self.path, query="销售")["cells"][0]["address"], "A1")
        server.tool("find_in_file", path=self.path, query="", error=True)
        server.tool("list_file_formulas", path=self.path, expected_sha256="0" * 64, error=True)
        if VERSION in {"0.6.0", "0.6.1", "0.6.2", "0.6.3", "0.7.0", "0.8.0"}:
            from openpyxl import Workbook

            book = Workbook()
            book.active.append([1, True, "1", 1, "#DIV/0!", "1"])
            book.save(self.file)
            hits = server.tool("find_file_duplicates", path=self.path, limit=1)
            self.assertEqual(hits["cells"], [{"address": "D1", "value": 1, "first_address": "A1"}])
            page = server.tool("find_file_duplicates", path=self.path, start=hits["next_start"],
                               expected_sha256=hits["sha256"])
            self.assertEqual(page["cells"][0]["first_address"], "C1")
            self.assertEqual(server.tool("list_file_errors", path=self.path)["cells"][0]["address"], "E1")
            self.assertFalse(server.tool("list_file_errors", path=self.path, range="A1:D1")["cells"])
        region = dict(sheet="Report", range="A1:B2")
        ops = [
            dict(type="addSheet", sheet="Report"),
            dict(type="format", **region, wrap=True, fill="#FFFF00"),
            dict(type="setRowHeight", sheet="Report", range="A1:A2", height=23),
            dict(type="setBorders", **region, style="outline", color="#336699"),
            dict(type="setVerticalAlignment", **region, align="top"),
            dict(type="setTextRotation", **region, degrees=-30),
            dict(type="clearFill", **region),
        ]
        server.tool(CREATE, output=str(self.out), operations=ops)
        sheet = load_workbook(self.out).active
        self.assertEqual(sheet.row_dimensions[2].height, 23)
        self.assertEqual(sheet["B2"].border.right.color.rgb, "FF336699")
        self.assertFalse(sheet["A1"].border.right.style)
        self.assertTrue(sheet["A1"].alignment.wrap_text)
        self.assertEqual(sheet["A1"].alignment.textRotation, 120)
        self.assertEqual(sheet["A1"].alignment.vertical, "top")
        self.assertIsNone(sheet["A1"].fill.patternType)

    def test_sheets_and_ranges_without_site_packages(self):
        self.assertEqual(CATALOG["id"], "ash/sheets")
        self.assertEqual(CATALOG["developer"], "Ash")
        fixture(self.file)
        server = Server(self, isolated=True)
        tools = server.request("tools/list", {})["tools"]
        self.assertEqual([t["name"] for t in tools], [READ, *EXTRA_READS])
        first = server.tool(READ, path=self.path, limit=2)
        self.assertEqual(first["sheets"], ["Private", "Report"])
        self.assertEqual(first["sheet"], "Report")
        self.assertEqual(
            first["cells"],
            [{"address": "A1", "value": "销售额!"}, {"address": "B1", "value": 11}],
        )
        self.assertEqual(first["next_start"], 3)
        args = dict(path=self.path, start=3, expected_sha256=first["sha256"])
        second = server.tool(READ, **args)
        self.assertEqual(
            second["cells"],
            [
                {"address": "C1", "value": 12, "formula": "=B1+1"},
                {"address": "D1", "value": True},
            ],
        )
        self.assertIsNone(second["next_start"])
        private = server.tool(
            READ, path=self.path, sheet="Private", range="B2:C3"
        )
        self.assertEqual(private["cells"], [{"address": "B2", "value": "Office"}])
        self.assertEqual(
            server.tool(READ, path=self.path, range="C1")["cells"],
            second["cells"][:1],
        )
        fixture(self.file, text="changed")
        server.tool(READ, error=True, **args)

    def test_input_and_package_limits(self):
        fixture(self.file, text="甲" * 16000)
        server = Server(self, isolated=True)
        page = server.tool(READ, path=self.path)
        self.assertEqual(page["next_start"], 2)
        second = server.tool(
            READ, path=self.path, start=2, expected_sha256=page["sha256"]
        )
        self.assertEqual(
            second["cells"][0], dict(address="A1", value="!", offset=16000)
        )
        for args in (
            {"range": "A0"},
            {"range": "B2:A3"},
            {"range": "A1:XFE1"},
            {"range": "a1"},
            {"sheet": "missing"},
            {"limit": 0},
            {"limit": True},
            {"start": 2},
            {"expected_sha256": None},
            {"path": "relative.xlsx"},
            {"path": "//host/share/a.xlsx"},
        ):
            server.tool(READ, error=True, **{"path": self.path, **args})
        fixture(self.file, target="https://example.org/a.xlsx")
        server.tool(READ, error=True, path=self.path)
        fixture(self.file, text="<!DOCTYPE bad>")
        server.tool(READ, error=True, path=self.path)
        self.file.write_bytes(b"invalid")
        server.tool(READ, error=True, path=self.path)
        server.proc.stdin.write(b"x" * 140000 + b"\n")
        server.proc.stdin.flush()
        self.assertEqual(
            json.loads(server.proc.stdout.readline())["error"]["code"], -32600
        )
        self.assertEqual(server.request("ping", {}), {})

    def test_create_and_revise_without_overwriting(self):
        from openpyxl import load_workbook

        server = Server(self)
        tools = server.request("tools/list", {})["tools"]
        self.assertEqual([tool["name"] for tool in tools], [READ, *EXTRA_READS, CREATE, EDIT_COPY])
        if VERSION != "0.1.0":
            for tool in tools:
                self.assertEqual(tool["_meta"]["ash/toolNamespace"], "excel")
        sheet = "汇总"
        initial = [
            dict(type="addSheet", sheet=sheet),
            dict(
                type="setValues",
                sheet=sheet,
                range="A1:B3",
                values=[["=literal", "Amount"], ["笔记", 20], [True, 45.5]],
            ),
            dict(type="setFormula", sheet=sheet, range="B4", formula="=SUM(B2:B3)"),
            dict(type="format", sheet=sheet, range="A1:B1", bold=True, fill="#112233"),
        ]
        created = server.tool(CREATE, output=self.path, operations=initial)
        original = self.file.read_bytes()
        self.assertEqual(created["sha256"], hashlib.sha256(original).hexdigest())
        self.assertTrue(created["saved"])
        self.assertEqual(created["sheets"], [sheet])
        book = load_workbook(self.file)
        self.assertEqual(book.active["A1"].data_type, "s")
        self.assertEqual(book.active["A1"].value, "=literal")
        self.assertEqual(book.active["B4"].value, "=SUM(B2:B3)")
        self.assertEqual(book.active["B4"].data_type, "f")
        self.assertEqual(book.active["B1"].fill.fgColor.rgb, "FF112233")
        self.assertTrue(book.active["A1"].font.bold)
        book.close()
        read = server.tool(READ, path=self.path)
        self.assertEqual(
            read["cells"][-1],
            {"address": "B4", "value": None, "formula": "=SUM(B2:B3)"},
        )
        updates = [
            dict(type="addSheet", sheet="Details"),
            dict(type="setValues", sheet=sheet, range="A2:B2", values=[[None, 42]]),
            dict(
                type="setFormula",
                sheet=sheet,
                range="B4",
                formula="=ROUND(AVERAGE(B2:B3),2)",
            ),
            dict(
                type="format",
                sheet=sheet,
                range="B2:B4",
                numberFormat="0.00",
                italic=True,
            ),
        ]
        args = dict(
            path=self.path, expected_sha256=read["sha256"], output=str(self.out)
        )
        server.tool(CREATE, error=True, output=self.path, operations=initial)
        server.tool(
            EDIT_COPY,
            error=True,
            operations=updates,
            **{**args, "expected_sha256": "0" * 64},
        )
        self.assertFalse(self.out.exists())
        result = server.tool(EDIT_COPY, operations=updates, **args)
        self.assertEqual(result["sheets"], [sheet, "Details"])
        self.assertEqual(
            result["sha256"], hashlib.sha256(self.out.read_bytes()).hexdigest()
        )
        self.assertEqual(self.file.read_bytes(), original)
        copy = load_workbook(self.out)
        self.assertIsNone(copy.active["A2"].value)
        self.assertEqual(copy.active["B2"].value, 42)
        self.assertTrue(copy.active["B2"].font.italic)
        self.assertEqual(copy.active["B4"].number_format, "0.00")
        self.assertEqual(copy.active["B4"].value, updates[2]["formula"])
        copy.close()
        server.tool(EDIT_COPY, error=True, operations=updates, **args)

    @unittest.skipUnless(VERSION in {"0.3.0", "0.4.0", "0.5.0", "0.5.1", "0.6.0", "0.6.1", "0.6.2", "0.6.3", "0.7.0", "0.8.0"}, "Grid and layout tools")
    def test_formulas_format_and_layout(self):
        from openpyxl import load_workbook

        server = Server(self)
        grid = dict(type="setFormulas", sheet="Data", range="C2:C3", formulas=[["=A2*B2"], ["=A3*B3"]])
        edits = [
            dict(type="addSheet", sheet="Data"),
            dict(type="setValues", sheet="Data", range="A1:C3",
                 values=[["Units", "Price", "Subtotal"], [2, 10, None], [4, 12, None]]),
            grid,
            dict(type="format", sheet="Data", range="C1:C3", align="center", wrap=True,
                 size=14, color="#345678", numberFormat="0.00"),
            dict(type="setColumnWidth", sheet="Data", range="A1:C1", width=18),
            dict(type="freezePanes", sheet="Data", cell="B2"),
            dict(type="autoFilter", sheet="Data", range="A1:C3"),
        ]
        for bad in [
            {**grid, "formulas": [["=B2"]]},
            {**grid, "formulas": [["=A2"], ["=INDIRECT(B2)"]]},
            {**edits[3], "size": True}, {**edits[3], "align": "middle"},
            {**edits[4], "width": 0}, {**edits[5], "cell": "A1:B2"},
        ]:
            server.tool(CREATE, error=True, output=self.path, operations=[edits[0], bad])
            self.assertFalse(self.file.exists())
        created = server.tool(CREATE, output=self.path, operations=edits)
        server.tool(EDIT_COPY, path=self.path, output=str(self.out), expected_sha256=created["sha256"],
                    operations=[dict(type="clearRange", sheet="Data", range="C3")])
        sheet = load_workbook(self.out).active
        self.assertEqual(sheet["C2"].value, "=A2*B2")
        self.assertIsNone(sheet["C3"].value)
        self.assertEqual(sheet["C3"].number_format, "0.00")
        self.assertEqual(sheet["C3"].alignment.horizontal, "center")
        self.assertTrue(sheet["C3"].alignment.wrap_text)
        self.assertEqual(sheet["C3"].font.color.rgb, "FF345678")
        self.assertEqual(sheet["C3"].font.size, 14)
        self.assertEqual(sheet.column_dimensions["C"].width, 18)
        self.assertEqual(sheet.freeze_panes, "B2")
        self.assertEqual(sheet.auto_filter.ref, "A1:C3")
        self.assertEqual(load_workbook(self.file).active["C3"].value, "=A3*B3")

    def test_write_rejections(self):
        server = Server(self)
        sheet = "Sales"
        add = dict(type="addSheet", sheet=sheet)
        formula = dict(type="setFormula", sheet=sheet, range="B1", formula="=A1+1")
        style = dict(type="format", sheet=sheet, range="A1")
        for op in (
            add,
            {**add, "sheet": "bad:name"},
            style,
            {**style, "bold": 1},
            {**style, "fill": "red"},
            {**style, "numberFormat": "unauthorized"},
            {**style, "bold": True, "range": "A1:A1025"},
            {**formula, "formula": "=Sheet2!A1"},
            {**formula, "formula": "=UNKNOWN(A1)"},
            {**formula, "formula": "=LOG10(A1)"},
            {**formula, "formula": "=ROUND(A1)"},
            {**formula, "formula": "=SUM(B1:B2"},
            {**formula, "formula": "=1+"},
            {**formula, "formula": "=XFE1"},
            {**formula, "range": "A2:A3"},
            {**formula, "other": 1},
            dict(type="setValues", sheet=sheet, range="A1:B2", values=[[1], [2, 3]]),
        ):
            server.tool(
                CREATE, error=True, output=self.path, operations=[add, op]
            )
            self.assertFalse(self.file.exists())
        server.tool(CREATE, error=True, output=self.path, operations=[formula])
        server.tool(
            CREATE, error=True, output="relative.xlsx", operations=[add]
        )
        self.assertFalse(self.file.exists())


if __name__ == "__main__":
    unittest.main()
