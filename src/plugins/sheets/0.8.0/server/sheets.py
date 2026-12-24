#!/usr/bin/env python3
"""Read versioned XLSX ranges and create or edit separate files over MCP stdio."""

import hashlib
import io
import json
import math
import posixpath
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError

# The host runs packaged Python in isolated mode (-I -B). Only this signed
# package supplies the writer module. Reading never imports third-party code.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from writer import (  # noqa: E402
    BookError,
    file_tools,
    render_book,
    point,
    bounds,
    sheet_name,
    SHEET,
    RANGE,
)

MAX_FILE = 32 * 1024 * 1024
MAX_XML = 32 * 1024 * 1024
MAX_REQUEST = 128 * 1024
MAX_TEXT = 16_000
W = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"
TOOL = {
    "name": "read_file",
    "description": (
        "Read worksheet names and nonempty cells from a selected range (default first visible worksheet) from one user-selected local XLSX. "
        "For continuation, send next_start as start and the original sha256 as expected_sha256."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "minLength": 1,
                "maxLength": 4096,
                "description": "Absolute local .xlsx path on the tool host.",
            },
            "sheet": SHEET,
            "range": RANGE,
            "start": {"type": "integer", "minimum": 1, "default": 1},
            "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 50},
            "expected_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        },
        "required": ["path"],
        "additionalProperties": False,
    },
    "annotations": {"readOnlyHint": True, "openWorldHint": False},
}


def xml_bytes(archive, name):
    if name not in archive.namelist() or archive.getinfo(name).file_size > MAX_XML:
        raise BookError("Missing XLSX part or XML over 32 MiB.")
    data = archive.read(name)
    if b"\0" in data or b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise BookError("Only XLSX XML without DTDs is supported.")
    return data


def worksheets(archive):
    parts = archive.infolist()
    if (
        len(parts) > 4096
        or len(set(archive.namelist())) != len(parts)
        or sum(p.file_size for p in parts) > 128 * 1024 * 1024
        or any(p.compress_type not in (0, 8) for p in parts)
        or "[Content_Types].xml" not in archive.namelist()
    ):
        raise BookError("Unsupported or oversized XLSX package.")
    book = ET.fromstring(xml_bytes(archive, "xl/workbook.xml"))
    if book.tag != W + "workbook":
        raise BookError("Expected an Excel workbook.")
    rels = ET.fromstring(xml_bytes(archive, "xl/_rels/workbook.xml.rels"))
    mapping = {}
    for rel in rels.findall(REL):
        if rel.get("Type") != R + "/worksheet":
            continue
        key = rel.get("Id")
        part = posixpath.normpath(posixpath.join("/xl", rel.get("Target", "")))
        if (
            not key
            or key in mapping
            or rel.get("TargetMode", "Internal") != "Internal"
            or not re.fullmatch(r"/xl/worksheets/[^/\\]+\.xml", part)
        ):
            raise BookError("Expected unique, internal worksheet relationships.")
        mapping[key] = part[1:]
    sheets = {}
    visible = None
    for item in book.findall(f"{W}sheets/{W}sheet"):
        part = mapping.get(item.get(f"{{{R}}}id"))
        if not part:  # Exclude chart sheets.
            continue
        name = sheet_name(item.get("name"))
        if name in sheets or part not in archive.namelist() or len(sheets) >= 512:
            raise BookError("Expected up to 512 unique worksheets.")
        sheets[name] = part
        if visible is None and item.get("state", "visible") == "visible":
            visible = name
    if visible is None:
        raise BookError("Open a workbook with a visible worksheet.")
    return sheets, visible


def rich_text(element):
    if element is None:
        return ""
    return "".join(
        child.text or "" if child.tag == W + "t" else child.findtext(W + "t", "")
        for child in element
        if child.tag in (W + "t", W + "r")
    )


def shared_strings(archive):
    strings = []
    for _, element in ET.iterparse(
        io.BytesIO(xml_bytes(archive, "xl/sharedStrings.xml"))
    ):
        if element.tag == W + "si":
            strings.append(rich_text(element))
            element.clear()
    return strings


def cells(archive, part, region, errors_only=False):
    shared = None
    y, x, bottom, right = region
    stream = io.BytesIO(xml_bytes(archive, part))
    for _, cell in ET.iterparse(stream):
        if cell.tag == W + "row":
            cell.clear()
        if cell.tag != W + "c":
            continue
        address = cell.get("r", "")
        row, col = point(address)
        if not y <= row <= bottom or not x <= col <= right:
            cell.clear()
            continue
        kind = cell.get("t", "n")
        if errors_only and kind != "e":
            cell.clear()
            continue
        raw = cell.findtext(W + "v")
        formula = cell.find(W + "f")
        value = None
        if kind == "inlineStr":
            value = rich_text(cell.find(W + "is"))
        elif raw:
            if kind == "s":
                if shared is None:
                    shared = shared_strings(archive)
                index = int(raw)
                if not 0 <= index < len(shared):
                    raise BookError("Invalid shared string index.")
                value = shared[index]
            elif kind == "b":
                if raw not in ("0", "1", "false", "true"):
                    raise BookError("Invalid boolean cell.")
                value = raw in ("1", "true")
            elif kind == "n":
                value = int(raw) if re.fullmatch(r"-?[0-9]{1,15}", raw) else float(raw)
                if not math.isfinite(value):
                    raise BookError("Invalid numeric cell.")
            else:
                value = raw
        if formula is not None or value is not None:
            record = {"address": address, "value": value}
            if formula is not None:
                if len(formula.text or "") > 8192:
                    raise BookError("Formula exceeds the read limit.")
                record["formula"] = "=" + formula.text if formula.text else None
            yield record
        cell.clear()


def local_path(name):
    if (
        not isinstance(name, str)
        or not 1 <= len(name) <= 4096
        or "\0" in name
        or name.replace("\\", "/").startswith("//")
    ):
        raise BookError("Select a local XLSX file.")
    path = Path(name)
    if (
        not path.is_absolute()
        or path.suffix.lower() != ".xlsx"
        or ":" in name[len(path.drive) :]
    ):
        raise BookError("An absolute .xlsx path is required.")
    return path


def read_source(path, expected):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE:
        raise BookError("Select a regular local XLSX up to 32 MiB.")
    with path.open("rb") as source:
        data = source.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise BookError("The file exceeds 32 MiB.")
    digest = hashlib.sha256(data).hexdigest()
    if expected is not None and digest != expected:
        raise BookError("The workbook changed. Read the first page again.")
    return data, digest


def write_book(name, args):
    required = {"output", "operations"}
    if name == "edit_copy":
        required |= {"path", "expected_sha256"}
    if not isinstance(args, dict) or args.keys() != required:
        raise BookError("Check required fields for the requested file operation.")
    output = local_path(args["output"])
    if output.exists() or output.is_symlink():
        raise BookError("Choose a new output file. Existing files cannot be replaced.")
    source = None
    if name == "edit_copy":
        if not isinstance(args["expected_sha256"], str) or not re.fullmatch(
            "[0-9a-f]{64}", args["expected_sha256"]
        ):
            raise BookError("Read the original XLSX and supply its sha256.")
        path = local_path(args["path"])
        source, digest = read_source(path, args["expected_sha256"])
        with ZipFile(io.BytesIO(source)) as archive:
            worksheets(archive)
    result = render_book(source, args["operations"])
    if len(result) > MAX_FILE:
        raise BookError("The generated workbook exceeds 32 MiB.")
    with ZipFile(io.BytesIO(result)) as archive:
        sheets, _ = worksheets(archive)
    if source is not None:
        read_source(path, digest)
    with output.open("xb") as stream:
        stream.write(result)
    return {
        "sha256": hashlib.sha256(result).hexdigest(),
        "applied": len(args["operations"]),
        "saved": True,
        "sheets": list(sheets),
        "recalculated": args["operations"][-1]["type"] == "recalculate",
    }


def read_tool(name, description, paged=True, **fields):
    base = TOOL["inputSchema"]
    properties = {**base["properties"], **fields}
    if not paged:
        del properties["start"], properties["limit"]
    else:
        description += (
            " Continue with next_start as start and sha256 as expected_sha256."
        )
    return {
        **TOOL,
        "name": name,
        "description": description,
        "inputSchema": {
            **base,
            "properties": properties,
            "required": ["path", *fields],
        },
    }


READERS = {
    TOOL["name"]: TOOL,
    "find_in_file": read_tool(
        "find_in_file",
        "Search XLSX cell values and formulas on one sheet for a case-sensitive substring.",
        query={"type": "string", "minLength": 1, "maxLength": 256},
    ),
    "list_file_formulas": read_tool(
        "list_file_formulas",
        "List formula cells and cached results in an XLSX sheet or range.",
    ),
    "summarize_file_range": read_tool(
        "summarize_file_range",
        "Count and aggregate numeric values, including dates and cached results, in an XLSX sheet or range.",
        paged=False,
    ),
    "find_file_duplicates": read_tool(
        "find_file_duplicates",
        "Find repeated nonempty values after their first occurrence across the range. Compare exact text and cached values.",
    ),
    "list_file_errors": read_tool(
        "list_file_errors",
        "List stored XLSX errors including cached formula errors.",
    ),
}


def read_book(args, tool):
    schema = READERS[tool]["inputSchema"]
    if (
        not isinstance(args, dict)
        or args.keys() - schema["properties"].keys()
        or not set(schema["required"]) <= args.keys()
    ):
        raise BookError("Check the requested file tool fields.")
    query = args.get("query", "")
    if tool == "find_in_file" and (
        not isinstance(query, str) or not 1 <= len(query) <= 256
    ):
        raise BookError("Use a search string of 1 to 256 characters.")
    path = local_path(args.get("path"))
    start, limit = args.get("start", 1), args.get("limit", 50)
    if (
        type(start) is not int
        or start < 1
        or type(limit) is not int
        or not 1 <= limit <= 100
    ):
        raise BookError("Use a positive start and a limit of 1 to 100.")
    expected = args.get("expected_sha256")
    if "expected_sha256" in args or start > 1:
        if not isinstance(expected, str) or not re.fullmatch("[0-9a-f]{64}", expected):
            raise BookError("Use the original sha256 for subsequent reads.")
    data, digest = read_source(path, expected)

    with ZipFile(io.BytesIO(data)) as archive:
        sheets, visible = worksheets(archive)
        name = sheet_name(args.get("sheet", visible))
        if name not in sheets:
            raise BookError("Choose an existing worksheet by its exact name.")
        region = bounds(args["range"]) if "range" in args else (1, 1, 1048576, 16384)
        result = {
            "sha256": digest,
            "sheets": list(sheets),
            "sheet": name,
            "range": args.get("range"),
            "cells": [],
            "next_start": None,
            "notes": "Nonempty cells only. Dates may be serials. Formula values are cached and can be missing or stale. Shared formula followers can omit the formula text.",
        }
        records = cells(archive, sheets[name], region, tool == "list_file_errors")
        seen = {}
        key_size = 0
        if tool == "summarize_file_range":
            del result["cells"], result["next_start"]
            result.update(nonempty=0, formulas=0, numbers=0, sum=0, min=None, max=None)
            for cell in records:
                result["nonempty"] += 1
                result["formulas"] += int("formula" in cell)
                value = cell["value"]
                if type(value) not in (int, float):
                    continue
                if not result["numbers"]:
                    result["min"] = result["max"] = value
                result["numbers"] += 1
                result["sum"] += value
                if not math.isfinite(result["sum"]):
                    raise BookError("Numeric total exceeds the supported range.")
                result["min"] = min(result["min"], value)
                result["max"] = max(result["max"], value)
            result["average"] = (
                result["sum"] / result["numbers"] if result["numbers"] else None
            )
            return result
        index = used = 0
        for cell in records:
            value = cell["value"]
            if tool == "find_file_duplicates":
                if value is None or value == "":
                    continue
                key = (type(value) is bool, value)
                if key not in seen:
                    key_size += len(value) if isinstance(value, str) else 0
                    if len(seen) >= 100000 or key_size > 4000000:
                        raise BookError("Choose a smaller range for duplicate analysis.")
                    seen[key] = cell["address"]
                    continue
                cell["first_address"] = seen[key]
            if tool == "list_file_formulas" and "formula" not in cell:
                continue
            if (
                query
                and query not in (cell.get("formula") or "")
                and (value is None or query not in str(value))
            ):
                continue
            size = len(value) if isinstance(value, str) else 0
            overhead = len(cell.get("formula") or "")
            chunk = MAX_TEXT - overhead
            for offset in range(0, max(size, 1), chunk):
                index += 1
                if index < start:
                    continue
                amount = overhead + min(size - offset, chunk)
                if len(result["cells"]) >= limit or amount + used > MAX_TEXT:
                    result["next_start"] = index
                    return result
                if size > chunk:
                    result["cells"].append(
                        {
                            **cell,
                            "value": value[offset : offset + chunk],
                            "offset": offset,
                        }
                    )
                else:
                    result["cells"].append(cell)
                used += amount
        if start > 1 and index < start:
            raise BookError("Start is beyond the selected range.")
        return result


def handle(message):
    reply = {"jsonrpc": "2.0", "id": None}
    if (
        not isinstance(message, dict)
        or message.get("jsonrpc") != "2.0"
        or not isinstance(message.get("method"), str)
    ):
        return {**reply, "error": {"code": -32600, "message": "Invalid request"}}
    if "id" not in message:
        return None
    if type(message["id"]) not in (str, int):
        return {**reply, "error": {"code": -32600, "message": "Invalid request ID"}}
    reply["id"] = message["id"]
    method, params = message["method"], message.get("params", {})
    if not isinstance(params, dict):
        return {
            **reply,
            "error": {"code": -32602, "message": "Expected object parameters"},
        }
    if method == "initialize":
        versions = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
        version = params.get("protocolVersion")
        result = {
            "protocolVersion": version if version in versions else versions[0],
            "serverInfo": {"name": "excel-files", "version": "0.8.0"},
            "capabilities": {"tools": {}},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {
            "tools": [
                {**tool, "_meta": {"ash/toolNamespace": "excel"}}
                for tool in [*READERS.values(), *file_tools()]
            ]
        }
    elif method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str) or name not in (
            *READERS,
            "create_workbook",
            "edit_copy",
        ):
            return {**reply, "error": {"code": -32602, "message": "Unknown tool"}}
        try:
            args = params.get("arguments")
            value = read_book(args, name) if name in READERS else write_book(name, args)
            text = json.dumps(value, ensure_ascii=False)
            failed = False
        except BookError as error:
            text, failed = str(error), True
        except (
            OSError,
            ValueError,
            BadZipFile,
            ET.ParseError,
            RuntimeError,
            EOFError,
            ZlibError,
        ):
            text, failed = "Cannot read this file as an unprotected XLSX.", True
        result = {"content": [{"type": "text", "text": text}], "isError": failed}
    else:
        return {**reply, "error": {"code": -32601, "message": "Method not found"}}
    return {**reply, "result": result}


def main():
    while line := sys.stdin.buffer.readline(MAX_REQUEST + 1):
        if len(line) > MAX_REQUEST:
            # Do not interpret the tail of an oversized line as a second request.
            while line and not line.endswith(b"\n"):
                line = sys.stdin.buffer.readline(MAX_REQUEST + 1)
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Request too large"},
            }
        else:
            try:
                response = handle(json.loads(line.decode("utf-8")))
            except (ValueError, RecursionError):
                response = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": "Parse error"},
                }
        if response is not None:
            sys.stdout.buffer.write(json.dumps(response).encode("ascii") + b"\n")
            sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
