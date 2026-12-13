"""Shared XLSX coordinates and copy-only workbook operations."""

import io
import math
import re
import warnings
from copy import copy
from importlib.util import find_spec
from zipfile import ZipFile


class BookError(Exception):
    pass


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
FIELDS = {
    "addSheet": {"sheet": SHEET},
    "setValues": {**TARGET, "values": VALUES},
    "setFormula": {
        **TARGET,
        "formula": {"type": "string", "maxLength": 512, "pattern": "^="},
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
    for name in ("sheets_create", "sheets_edit_copy"):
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
        if name == "sheets_edit_copy":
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
                        if name == "sheets_create"
                        else "Edit an XLSX copy using the sha256 from sheets_read. "
                    )
                    + "Never overwrite. Use exact sheet names and uppercase A1 ranges of up to 1024 cells. "
                    "Use rectangular literal values, null to clear or setFormula for one cell with local A1 references, "
                    "arithmetic, SUM, MIN, MAX, COUNT, AVERAGE or ROUND. Does not recalculate."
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
    if (
        not isinstance(value, str)
        or not value.startswith("=")
        or not 2 <= len(value) <= 512
    ):
        raise BookError("Use a formula beginning with = and up to 512 characters.")
    tokens = re.findall(
        r"(?:SUM|MIN|MAX|COUNT|AVERAGE|ROUND)(?=\()|[A-Z]{1,3}[0-9]+|[0-9]+(?:\.[0-9]+)?|[()+*/^,:%-]",
        value[1:],
    )
    if "".join(tokens) != value[1:]:
        raise BookError(
            "Use only local references, arithmetic and the supported functions."
        )
    # A name ending in digits can also be a valid cell reference. Only the
    # six allowed function names may introduce a parenthesized argument list.
    cursor = 0
    invalid = BookError("Check the formula syntax and function arguments.")

    def peek():
        return tokens[cursor] if cursor < len(tokens) else None

    def expression():
        nonlocal cursor
        while True:
            if peek() in ("+", "-"):
                cursor += 1
            token = peek()
            if not token:
                raise invalid
            cursor += 1
            if token == "(" or token.isalpha():
                if token != "(":
                    cursor += (
                        1  # Function tokens always precede an opening parenthesis.
                    )
                expression()
                argc = 1
                while token != "(" and peek() == ",":
                    cursor += 1
                    expression()
                    argc += 1
                if peek() != ")" or (token == "ROUND" and argc != 2):
                    raise invalid
                cursor += 1
            elif token[0].isalpha():
                point(token)
                if peek() == ":":
                    cursor += 1
                    point(peek() or "")
                    cursor += 1
            elif not token[0].isdigit():
                raise invalid
            if peek() == "%":
                cursor += 1
            if peek() not in ("+", "-", "*", "/", "^"):
                return
            cursor += 1

    expression()
    if peek() is not None:
        raise invalid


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
    sheet_name(op["sheet"])
    if name == "addSheet":
        return
    y, x, bottom, right = bounds(op["range"])
    rows, cols = bottom - y + 1, right - x + 1
    if rows * cols > 1024:
        raise BookError("Edit at most 1024 cells per operation.")
    if name == "setValues":
        values = op["values"]
        if (
            not isinstance(values, list)
            or len(values) != rows
            or any(
                not isinstance(row, list)
                or len(row) != cols
                or not all(map(literal, row))
                for row in values
            )
        ):
            raise BookError(
                "Provide a rectangular grid of literal values matching the range."
            )
    elif name == "setFormula":
        if rows * cols != 1:
            raise BookError("Set a formula in one cell.")
        check_formula(op["formula"])
    elif (
        any(type(op[k]) is not bool for k in extra & {"bold", "italic"})
        or (
            "numberFormat" in extra
            and op["numberFormat"] not in STYLE["numberFormat"]["enum"]
        )
        or (
            "fill" in extra
            and (
                not isinstance(op["fill"], str)
                or not re.fullmatch(STYLE["fill"]["pattern"], op["fill"])
            )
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
    y, x, bottom, right = region
    for r in range(y, bottom + 1):
        for c in range(x, right + 1):
            cell = sheet.cell(r, c)
            if isinstance(cell, MergedCell) or (
                cell.data_type == "f" and not isinstance(cell.value, str)
            ):
                raise BookError(
                    "Choose ordinary cells outside merged and array formulas."
                )
            if kind == "setValues":
                value = op["values"][r - y][c - x]
                cell.value = value
                if isinstance(value, str):
                    # openpyxl infers formulas and error codes from certain strings.
                    cell.data_type = "s"
            elif kind == "setFormula":
                cell.value = op["formula"]
            else:
                if "bold" in op or "italic" in op:
                    font = copy(cell.font)
                    if "bold" in op:
                        font.bold = op["bold"]
                    if "italic" in op:
                        font.italic = op["italic"]
                    cell.font = font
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
    if not source and edits[0]["type"] != "addSheet":
        raise BookError("Start a new workbook with addSheet.")
    try:
        from openpyxl import Workbook, load_workbook
    except ImportError as exc:
        raise BookError("The Sheets writer could not load openpyxl. Reinstall the plugin.") from exc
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
                apply(book, op, region)
            if book.calculation:
                book.calculation.fullCalcOnLoad = True
            output = io.BytesIO()
            book.save(output)
            data = output.getvalue()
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
