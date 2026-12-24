"""Shared XLSX coordinates and copy-only workbook operations."""

import io
import math
import re
import warnings
from copy import copy
from importlib.util import find_spec
from zipfile import ZipFile

from calculation import BookError, formula as parse_formula, recalculate


def point(address):
    match = re.fullmatch(r"([A-Z]{1,3})([1-9][0-9]{0,6})", address)
    if match:
        col = 0
        for ch in match[1]:
            col = col * 26 + ord(ch) - 64
        row = int(match[2])
        if row <= 1048576 and col <= 16384:
            return row, col
    raise BookError("Use uppercase A1 references inside the worksheet.")


def bounds(address):
    if not isinstance(address, str):
        raise BookError("Select a worksheet range.")
    start, sep, end = address.partition(":")
    y, x = point(start)
    bottom, right = point(end) if sep else (y, x)
    if bottom < y or right < x:
        raise BookError("Give the upper left cell first.")
    return y, x, bottom, right


def sheet_name(value):
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > 31
        or value.startswith("'")
        or value.endswith("'")
        or re.search(r"[\x00-\x1f\ud800-\udfff\\/*?:\[\]]", value)
    ):
        raise BookError("Use a valid worksheet name up to 31 characters.")
    return value


SHEET = {"type": "string", "minLength": 1, "maxLength": 31}
RANGE = {
    "type": "string",
    "pattern": r"^[A-Z]{1,3}[1-9][0-9]{0,6}(:[A-Z]{1,3}[1-9][0-9]{0,6})?$",
}
TARGET = {"sheet": SHEET, "range": RANGE}
STYLE = {
    "bold": {"type": "boolean"},
    "italic": {"type": "boolean"},
    "fill": {"type": "string", "pattern": "^#[a-fA-F0-9]{6}$"},
    "color": {"type": "string", "pattern": "^#[a-fA-F0-9]{6}$"},
    "size": {"type": "integer", "minimum": 1, "maximum": 400},
    "align": {"type": "string", "enum": ["left", "center", "right"]},
    "wrap": {"type": "boolean"},
    "numberFormat": {
        "type": "string",
        "enum": ["0", "0.00", "#,##0", "#,##0.00", "0%", "0.00%", "yyyy-mm-dd"],
    },
}
VALUES = {
    "type": "array",
    "minItems": 1,
    "maxItems": 1024,
    "items": {
        "type": "array",
        "minItems": 1,
        "maxItems": 1024,
        "items": {"type": ["string", "number", "boolean", "null"]},
    },
}
FORMULA = {"type": "string", "maxLength": 512, "pattern": "^="}
FIELDS = {
    "recalculate": {},
    "addChart": {
        **TARGET,
        "chartType": {"type": "string", "enum": ["column", "bar", "line", "pie"]},
        "anchor": RANGE,
        "title": {"type": "string", "minLength": 1, "maxLength": 128},
    },
    "conditionalFormat": {
        **TARGET,
        "operator": {
            "type": "string",
            "enum": [
                "lessThan",
                "greaterThan",
                "equal",
                "greaterThanOrEqual",
                "lessThanOrEqual",
                "notEqual",
            ],
        },
        "threshold": {"type": "number", "minimum": -1e15, "maximum": 1e15},
        "fill": STYLE["fill"],
    },
    "validateList": {
        **TARGET,
        "items": {
            "type": "array",
            "minItems": 1,
            "maxItems": 100,
            "items": {"type": "string", "minLength": 1, "maxLength": 255},
        },
    },
    "validateNumber": {
        **TARGET,
        "minimum": {"type": "number"},
        "maximum": {"type": "number"},
    },
    "addSheet": {"sheet": SHEET},
    "setValues": {**TARGET, "values": VALUES},
    "setFormula": {**TARGET, "formula": FORMULA},
    "setFormulas": {
        **TARGET,
        "formulas": {**VALUES, "items": {**VALUES["items"], "items": FORMULA}},
    },
    "clearRange": TARGET,
    "freezePanes": {
        "sheet": SHEET,
        "cell": {
            **RANGE,
            "description": "First scrollable cell, e.g. B2. A1 unfreezes.",
        },
    },
    "setColumnWidth": {
        **TARGET,
        "width": {"type": "integer", "minimum": 1, "maximum": 255},
    },
    "autoFilter": TARGET,
    "setRowHeight": {
        **TARGET,
        "height": {"type": "integer", "minimum": 1, "maximum": 409},
    },
    "setTextRotation": {
        **TARGET,
        "degrees": {"type": "integer", "minimum": -90, "maximum": 90},
    },
    "setVerticalAlignment": {
        **TARGET,
        "align": {"type": "string", "enum": ["top", "center", "bottom"]},
    },
    "clearFill": TARGET,
    "setBorders": {
        **TARGET,
        "style": {"type": "string", "enum": ["grid", "outline"]},
        "color": STYLE["color"],
    },
    "format": TARGET,
}


def file_tools():
    if find_spec("openpyxl") is None:
        return []
    variants = [
        {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "type": {"const": name},
                **fields,
                **(STYLE if name == "format" else {}),
            },
            "required": ["type", *fields],
        }
        for name, fields in FIELDS.items()
    ]
    tools = []
    for name in ("create_workbook", "edit_copy"):
        fields = {
            "output": {
                "type": "string",
                "description": "New absolute local .xlsx path.",
            },
            "operations": {
                "type": "array",
                "minItems": 1,
                "maxItems": 100,
                "items": {"oneOf": variants},
            },
        }
        if name == "edit_copy":
            fields.update(
                path={"type": "string"},
                expected_sha256={"type": "string", "pattern": "^[0-9a-f]{64}$"},
            )
        tools.append(
            {
                "name": name,
                "description": (
                    (
                        "Create an XLSX. Begin with addSheet. "
                        if name == "create_workbook"
                        else "Edit an XLSX copy using the sha256 from read_file. "
                    )
                    + "Never overwrite. Use exact sheet names and uppercase A1 ranges of up to 1024 cells. "
                    "Use rectangular values or formulas. clearRange preserves formatting. Formulas support local A1 references, "
                    "arithmetic, SUM, MIN, MAX, COUNT, AVERAGE or ROUND. End with recalculate to write numeric formula caches for all sheets. Unsupported formulas block that operation."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": fields,
                    "required": list(fields),
                    "additionalProperties": False,
                },
                "annotations": {
                    "readOnlyHint": False,
                    "destructiveHint": False,
                    "openWorldHint": False,
                },
            }
        )
    return tools


def literal(value):
    return (
        value is None
        or type(value) is bool
        or (
            type(value) in (int, float) and abs(value) <= 1e307 and math.isfinite(value)
        )
        or (
            isinstance(value, str)
            and 1 <= len(value) <= 4096
            and not re.search(r"[\x00-\x09\x0b-\x1f\ud800-\udfff]", value)
        )
    )


def check_formula(value):
    parse_formula(value, point)


def validate(op):
    if (
        not isinstance(op, dict)
        or not isinstance(op.get("type"), str)
        or op["type"] not in FIELDS
    ):
        raise BookError("Unsupported XLSX operation.")
    name = op["type"]
    keys = op.keys() - {"type"}
    extra = keys - FIELDS[name].keys()
    if not FIELDS[name].keys() <= keys or (
        not extra or extra - STYLE.keys() if name == "format" else extra
    ):
        raise BookError("Check operation fields.")
    if name == "recalculate":
        return
    sheet_name(op["sheet"])
    if name == "addSheet":
        return
    if name == "freezePanes":
        bounds(op["cell"])
        if ":" in op["cell"]:
            raise BookError("Specify the first scrollable cell.")
        return
    y, x, bottom, right = bounds(op["range"])
    rows, cols = bottom - y + 1, right - x + 1
    if rows * cols > 1024:
        raise BookError("Edit at most 1024 cells per operation.")
    if name == "addChart":
        if (
            rows < 2
            or not 2 <= cols <= 9
            or op["chartType"] not in FIELDS[name]["chartType"]["enum"]
            or (op["chartType"] == "pie" and cols != 2)
        ):
            raise BookError(
                "Use a header, a category column and 1–8 series (one for pie)."
            )
        if (
            not isinstance(op["anchor"], str)
            or not isinstance(op["title"], str)
            or not literal(op["title"])
            or len(op["title"]) > 128
        ):
            raise BookError("Provide a chart title and one anchor cell.")
        point(op["anchor"])
    elif name == "conditionalFormat":
        if (
            op["operator"] not in FIELDS[name]["operator"]["enum"]
            or type(op["threshold"]) not in (int, float)
            or not abs(op["threshold"]) <= 1e15
            or not isinstance(op["fill"], str)
            or not re.fullmatch(STYLE["fill"]["pattern"], op["fill"])
        ):
            raise BookError("Choose a comparison, numeric threshold and #RRGGBB fill.")
    elif name == "validateList":
        items = op["items"]
        if (
            not isinstance(items, list)
            or not 1 <= len(items) <= 100
            or any(
                not isinstance(item, str)
                or not literal(item)
                or not item.strip()
                or re.search(r'[,;"\r\n]', item)
                for item in items
            )
            or len(",".join(items).encode("utf-16-le")) > 510
        ):
            raise BookError(
                "Use a short list without separators or quotes (255 characters total)."
            )
    elif name == "validateNumber":
        if (
            not all(
                type(op[k]) in (int, float) and abs(op[k]) <= 1e307
                for k in ("minimum", "maximum")
            )
            or op["minimum"] > op["maximum"]
        ):
            raise BookError("Provide an ordered numeric interval.")
    elif name == "setColumnWidth":
        if rows != 1 or type(op["width"]) is not int or not 1 <= op["width"] <= 255:
            raise BookError("Use a single row of columns with width 1 to 255.")
    elif name == "setRowHeight":
        if cols != 1 or type(op["height"]) is not int or not 1 <= op["height"] <= 409:
            raise BookError("Use one column of rows and a height of 1 to 409 points.")
    elif name == "setTextRotation":
        if type(op["degrees"]) is not int or not -90 <= op["degrees"] <= 90:
            raise BookError("Use whole degrees from -90 to 90.")
    elif name == "setVerticalAlignment":
        if op["align"] not in FIELDS[name]["align"]["enum"]:
            raise BookError("Choose top, center or bottom.")
    elif name == "setBorders":
        if (
            op["style"] not in FIELDS[name]["style"]["enum"]
            or not isinstance(op["color"], str)
            or not re.fullmatch(STYLE["color"]["pattern"], op["color"])
        ):
            raise BookError("Use grid or outline and a #RRGGBB border color.")
    elif name == "autoFilter":
        if rows < 2:
            raise BookError("Include a header and at least one data row.")
    elif name in ("setValues", "setFormulas"):
        values = op["values" if name == "setValues" else "formulas"]
        if (
            not isinstance(values, list)
            or len(values) != rows
            or any(
                not isinstance(row, list)
                or len(row) != cols
                or (name == "setValues" and not all(map(literal, row)))
                for row in values
            )
        ):
            raise BookError("Provide a rectangular grid matching the range.")
        if name == "setFormulas":
            for row in values:
                for formula in row:
                    check_formula(formula)
    elif name == "setFormula":
        if rows * cols != 1:
            raise BookError("Set a formula in one cell.")
        check_formula(op["formula"])
    elif (
        any(type(op[k]) is not bool for k in extra & {"bold", "italic", "wrap"})
        or (
            "numberFormat" in extra
            and op["numberFormat"] not in STYLE["numberFormat"]["enum"]
        )
        or (
            "size" in extra
            and (type(op["size"]) is not int or not 1 <= op["size"] <= 400)
        )
        or ("align" in extra and op["align"] not in STYLE["align"]["enum"])
        or any(
            not isinstance(op[k], str) or not re.fullmatch(STYLE[k]["pattern"], op[k])
            for k in extra & {"fill", "color"}
        )
    ):
        raise BookError("Check the format values.")
    return y, x, bottom, right


def apply(book, op, region):
    from openpyxl.cell.cell import MergedCell
    from openpyxl.styles import PatternFill

    kind, name = op["type"], op["sheet"]
    if kind == "addSheet":
        if any(s.casefold() == name.casefold() for s in book.sheetnames) or (
            book.security and book.security.lockStructure
        ):
            raise BookError("Choose a new sheet name in an unlocked workbook.")
        book.create_sheet(name)
        return
    if name not in [sheet.title for sheet in book.worksheets]:
        raise BookError("Select an existing worksheet.")
    sheet = book[name]
    if sheet.protection.sheet:
        raise BookError("This worksheet is protected.")
    if kind == "freezePanes":
        from openpyxl.worksheet.views import Selection

        # Reset the old pane selections before openpyxl creates the new ones.
        sheet.sheet_view.selection = [Selection()]
        sheet.freeze_panes = op["cell"]
        return
    y, x, bottom, right = region
    if kind == "addChart":
        from openpyxl.chart import BarChart, LineChart, PieChart, Reference

        chart = {
            "column": BarChart,
            "bar": BarChart,
            "line": LineChart,
            "pie": PieChart,
        }[op["chartType"]]()
        if isinstance(chart, BarChart):
            chart.type = "col" if op["chartType"] == "column" else "bar"
        chart.title = op["title"]
        chart.add_data(
            Reference(sheet, min_col=x + 1, max_col=right, min_row=y, max_row=bottom),
            titles_from_data=True,
        )
        chart.set_categories(Reference(sheet, min_col=x, min_row=y + 1, max_row=bottom))
        sheet.add_chart(chart, op["anchor"])
        return
    if kind == "conditionalFormat":
        from openpyxl.formatting.rule import CellIsRule

        fill = PatternFill("solid", fgColor="FF" + op["fill"][1:])
        sheet.conditional_formatting.add(
            op["range"],
            CellIsRule(
                operator=op["operator"], formula=[str(op["threshold"])], fill=fill
            ),
        )
        return
    if kind in ("validateList", "validateNumber"):
        from openpyxl.worksheet.datavalidation import DataValidation

        rule = (
            DataValidation(type="list", formula1='"' + ",".join(op["items"]) + '"')
            if kind == "validateList"
            else DataValidation(
                type="decimal",
                operator="between",
                formula1=str(op["minimum"]),
                formula2=str(op["maximum"]),
            )
        )
        rule.showErrorMessage = True
        rule.errorStyle = "stop"
        rule.error = "Choose a value allowed by this cell."
        from openpyxl.worksheet.cell_range import CellRange

        target = CellRange(op["range"])
        if any(
            not target.isdisjoint(existing)
            for validation in sheet.data_validations.dataValidation
            for existing in validation.ranges.ranges
        ):
            raise BookError("A validation rule already covers part of this range.")
        rule.add(op["range"])
        sheet.add_data_validation(rule)
        return
    if kind == "setColumnWidth":
        from openpyxl.utils import get_column_letter

        for col in range(x, right + 1):
            sheet.column_dimensions[get_column_letter(col)].width = op["width"]
        return
    if kind == "setRowHeight":
        for row in range(y, bottom + 1):
            sheet.row_dimensions[row].height = op["height"]
        return
    if kind == "autoFilter":
        if sheet.auto_filter.ref or sheet.tables:
            raise BookError("Choose a sheet without existing filters or tables.")
        sheet.auto_filter.ref = op["range"]
        return
    for r in range(y, bottom + 1):
        for c in range(x, right + 1):
            cell = sheet.cell(r, c)
            if isinstance(cell, MergedCell) or (
                cell.data_type == "f" and not isinstance(cell.value, str)
            ):
                raise BookError(
                    "Choose ordinary cells outside merged and array formulas."
                )
            if kind == "setBorders":
                from openpyxl.styles import Side

                edge = Side(style="thin", color="FF" + op["color"][1:].upper())
                border = copy(cell.border)
                for side, outside in (
                    ("top", r == y),
                    ("bottom", r == bottom),
                    ("left", c == x),
                    ("right", c == right),
                ):
                    if outside or op["style"] == "grid":
                        setattr(border, side, edge)
                cell.border = border
            elif kind == "clearFill":
                cell.fill = PatternFill()
            elif kind in ("setTextRotation", "setVerticalAlignment"):
                alignment = copy(cell.alignment)
                if kind == "setTextRotation":
                    angle = op["degrees"]
                    alignment.textRotation = angle if angle >= 0 else 90 - angle
                else:
                    alignment.vertical = op["align"]
                cell.alignment = alignment
            elif kind == "clearRange":
                cell.value = None
            elif kind == "setFormulas":
                cell.value = op["formulas"][r - y][c - x]
            elif kind == "setValues":
                value = op["values"][r - y][c - x]
                cell.value = value
                if isinstance(value, str):
                    # openpyxl infers formulas and error codes from certain strings.
                    cell.data_type = "s"
            elif kind == "setFormula":
                cell.value = op["formula"]
            else:
                if op.keys() & {"bold", "italic", "size", "color"}:
                    font = copy(cell.font)
                    if "bold" in op:
                        font.bold = op["bold"]
                    if "italic" in op:
                        font.italic = op["italic"]
                    if "color" in op:
                        font.color = "FF" + op["color"][1:].upper()
                    if "size" in op:
                        font.size = op["size"]
                    cell.font = font
                if "align" in op or "wrap" in op:
                    alignment = copy(cell.alignment)
                    if "align" in op:
                        alignment.horizontal = op["align"]
                    if "wrap" in op:
                        alignment.wrap_text = op["wrap"]
                    cell.alignment = alignment
                if "fill" in op:
                    cell.fill = PatternFill(
                        "solid", fgColor="FF" + op["fill"][1:].upper()
                    )
                if "numberFormat" in op:
                    cell.number_format = op["numberFormat"]


def check_parts(data):
    with ZipFile(io.BytesIO(data)) as archive:
        for name in archive.namelist():
            lower = name.lower()
            if "_xmlsignatures/" in lower or "vbaproject" in lower:
                raise BookError("Signed or macro-enabled workbooks are not editable.")
            if lower.endswith((".xml", ".rels")):
                xml = archive.read(name)
                if b"\0" in xml or b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
                    raise BookError("Unsupported XLSX XML.")
        return set(archive.namelist())


def render_book(source, edits):
    if not isinstance(edits, list) or not 1 <= len(edits) <= 100:
        raise BookError("Use 1–100 worksheet operations.")
    regions = [validate(op) for op in edits]
    calculate = edits[-1]["type"] == "recalculate"
    if any(op["type"] == "recalculate" for op in edits[:-1]):
        raise BookError("Use recalculate once as the final operation.")
    if not source and edits[0]["type"] != "addSheet":
        raise BookError("Start a new workbook with addSheet.")
    try:
        from openpyxl import Workbook, load_workbook
    except ImportError as exc:
        raise BookError(
            "The Excel writer could not load openpyxl. Reinstall the plugin."
        ) from exc
    try:
        with warnings.catch_warnings():
            warnings.filterwarnings("error", message=".*will be (removed|lost).*")
            if source:
                original = check_parts(source)
                book = load_workbook(io.BytesIO(source), rich_text=True)
            else:
                original = set()
                book = Workbook()
                book.remove(book.active)
            for op, region in zip(edits, regions):
                if op["type"] != "recalculate":
                    apply(book, op, region)
            if book.calculation:
                book.calculation.fullCalcOnLoad = True
            output = io.BytesIO()
            book.save(output)
            data = output.getvalue()
            if calculate:
                data = recalculate(book, data, point)
            # openpyxl inlines shared strings and drops the old calculation chain.
            if (
                original
                - check_parts(data)
                - {"xl/sharedStrings.xml", "xl/calcChain.xml"}
            ):
                raise BookError("The copy would lose original package parts.")
            reopened = load_workbook(io.BytesIO(data), read_only=True)
            try:
                if reopened.sheetnames != book.sheetnames:
                    raise BookError("The worksheet list changed while saving.")
            finally:
                reopened.close()
            return data
    except BookError:
        raise
    except Exception as exc:
        raise BookError(
            "Cannot edit this XLSX. Check worksheet names, cells and formatting."
        ) from exc
