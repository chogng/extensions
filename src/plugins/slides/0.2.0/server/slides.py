#!/usr/bin/env python3
"""Read slides in presentation order and write new PPTX files over MCP stdio."""

import hashlib
import io
import json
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
from writer import DeckError, file_tools, render_deck  # noqa: E402

MAX_FILE = 32 * 1024 * 1024
MAX_XML = 4 * 1024 * 1024
MAX_REQUEST = 128 * 1024
MAX_TEXT = 16_000
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"
TOOL = {
    "name": "read_file",
    "description": (
        "Read text shapes and table rows in slide order from one user-selected local PPTX. "
        "For continuation, send next_start as start and the original sha256 as expected_sha256."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "minLength": 1,
                "maxLength": 4096,
                "description": "Absolute local .pptx path on the tool host.",
            },
            "start": {"type": "integer", "minimum": 1, "default": 1},
            "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 20},
            "expected_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        },
        "required": ["path"],
        "additionalProperties": False,
    },
    "annotations": {"readOnlyHint": True, "openWorldHint": False},
}


def load_xml(archive, name):
    if name not in archive.namelist() or archive.getinfo(name).file_size > MAX_XML:
        raise DeckError("Missing PPTX part or XML over 4 MiB.")
    xml = archive.read(name).decode("utf-8-sig")
    if "\0" in xml or "<!DOCTYPE" in xml or "<!ENTITY" in xml:
        raise DeckError("Only UTF-8 PPTX XML without DTDs is supported.")
    return ET.fromstring(xml)


def slide_parts(archive):
    parts = archive.infolist()
    if (
        len(parts) > 4096
        or len(set(archive.namelist())) != len(parts)
        or sum(p.file_size for p in parts) > 128 * 1024 * 1024
        or any(p.compress_type not in (0, 8) for p in parts)
        or "[Content_Types].xml" not in archive.namelist()
    ):
        raise DeckError("Unsupported or oversized PPTX package.")
    presentation = load_xml(archive, "ppt/presentation.xml")
    if presentation.tag != P + "presentation":
        raise DeckError("Expected a PowerPoint presentation.")
    # The file name can differ from the slide's position after a reorder.
    rels = load_xml(archive, "ppt/_rels/presentation.xml.rels")
    mapping = {}
    for rel in rels.findall(REL):
        if rel.get("Type") != R + "/slide":
            continue
        key = rel.get("Id")
        part = posixpath.normpath(posixpath.join("/ppt", rel.get("Target", "")))
        if (
            not key
            or key in mapping
            or rel.get("TargetMode", "Internal") != "Internal"
            or not re.fullmatch(r"/ppt/slides/[^/\\]+\.xml", part)
        ):
            raise DeckError("Expected unique, internal slide relationships.")
        mapping[key] = part[1:]
    order = []
    for slide in presentation.findall(f"{P}sldIdLst/{P}sldId"):
        part = mapping.get(slide.get(f"{{{R}}}id"))
        if not part or part in order or part not in archive.namelist():
            raise DeckError("Invalid slide order.")
        order.append(part)
    return order


def shape_text(body):
    return "\n".join(
        "".join(
            (node.text or "") if node.tag == A + "t" else "\n"
            for node in para.iter()
            if node.tag in (A + "t", A + "br")
        )
        for para in body.findall(A + "p")
    )


def passages(archive, order):
    for index, name in enumerate(order, 1):
        slide = load_xml(archive, name)
        shapes = slide.find(f"{P}cSld/{P}spTree")
        if slide.tag != P + "sld" or shapes is None:
            raise DeckError("Invalid slide contents.")
        page = {"slide": index, "hidden": slide.get("show", "1") in ("0", "false")}
        found = False
        for shape in shapes:
            if shape.tag not in (P + "sp", P + "graphicFrame"):
                continue
            props = shape.find(f"*/{P}cNvPr")
            if props is None or not props.get("id", "").isdigit():
                raise DeckError("A shape is missing its ID.")
            location = {**page, "shapeId": int(props.get("id"))}
            body = shape.find(P + "txBody")
            if body is not None:
                found = True
                yield location, shape_text(body)
            for row, tr in enumerate(shape.findall(f".//{A}tbl/{A}tr"), 1):
                found = True
                yield (
                    {**location, "row": row},
                    "\t".join(
                        shape_text(cell) for cell in tr.findall(f"{A}tc/{A}txBody")
                    ),
                )
        if not found:
            yield page, ""


def local_path(name):
    if (
        not isinstance(name, str)
        or not 1 <= len(name) <= 4096
        or "\0" in name
        or name.replace("\\", "/").startswith("//")
    ):
        raise DeckError("Select a local PPTX file.")
    path = Path(name)
    if (
        not path.is_absolute()
        or path.suffix.lower() != ".pptx"
        or ":" in name[len(path.drive) :]
    ):
        raise DeckError("An absolute .pptx path is required.")
    return path


def read_source(path, expected):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE:
        raise DeckError("Select a regular local PPTX up to 32 MiB.")
    with path.open("rb") as source:
        data = source.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise DeckError("The file exceeds 32 MiB.")
    digest = hashlib.sha256(data).hexdigest()
    if expected is not None and digest != expected:
        raise DeckError("The presentation changed. Read the first page again.")
    return data, digest


def write_deck(name, args):
    required = {"output", "operations"}
    if name == "edit_copy":
        required |= {"path", "expected_sha256"}
    if not isinstance(args, dict) or args.keys() != required:
        raise DeckError("Check required fields for the requested file operation.")
    output = local_path(args["output"])
    if output.exists() or output.is_symlink():
        raise DeckError("Choose a new output file. Existing files cannot be replaced.")
    source = None
    if name == "edit_copy":
        if not isinstance(args["expected_sha256"], str) or not re.fullmatch(
            "[0-9a-f]{64}", args["expected_sha256"]
        ):
            raise DeckError("Read the original PPTX and supply its sha256.")
        path = local_path(args["path"])
        source, digest = read_source(path, args["expected_sha256"])
        with ZipFile(io.BytesIO(source)) as archive:
            slide_parts(archive)
    result = render_deck(source, args["operations"])
    if len(result) > MAX_FILE:
        raise DeckError("The generated presentation exceeds 32 MiB.")
    with ZipFile(io.BytesIO(result)) as archive:
        slide_count = len(slide_parts(archive))
    if source is not None:
        read_source(path, digest)
    with output.open("xb") as stream:
        stream.write(result)
    return {
        "sha256": hashlib.sha256(result).hexdigest(),
        "applied": len(args["operations"]),
        "saved": True,
        "slide_count": slide_count,
    }


def read_deck(args):
    if (
        not isinstance(args, dict)
        or args.keys() - TOOL["inputSchema"]["properties"].keys()
    ):
        raise DeckError("Expected path and optional start, limit, expected_sha256.")
    path = local_path(args.get("path"))
    start, limit = args.get("start", 1), args.get("limit", 20)
    if (
        type(start) is not int
        or start < 1
        or type(limit) is not int
        or not 1 <= limit <= 50
    ):
        raise DeckError("Use a positive start and a limit of 1 to 50.")
    expected = args.get("expected_sha256")
    if "expected_sha256" in args or start > 1:
        if not isinstance(expected, str) or not re.fullmatch("[0-9a-f]{64}", expected):
            raise DeckError("Use the original sha256 for subsequent reads.")
    data, digest = read_source(path, expected)

    with ZipFile(io.BytesIO(data)) as archive:
        order = slide_parts(archive)
        result = {
            "sha256": digest,
            "slide_count": len(order),
            "blocks": [],
            "next_start": None,
            "omissions": [
                "notes, masters, grouped objects, charts, images, comments and layout"
            ],
        }
        index = used = 0
        for location, text in passages(archive, order):
            for offset in range(0, max(1, len(text)), MAX_TEXT):
                index += 1
                if index < start:
                    continue
                chunk = text[offset : offset + MAX_TEXT]
                if len(result["blocks"]) == limit or used + len(chunk) > MAX_TEXT:
                    result["next_start"] = index
                    return result
                result["blocks"].append({**location, "offset": offset, "text": chunk})
                used += len(chunk)
        if start > 1 and index < start:
            raise DeckError("Start is beyond the presentation.")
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
            "serverInfo": {"name": "powerpoint-files", "version": "0.2.0"},
            "capabilities": {"tools": {}},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {
            "tools": [
                {**tool, "_meta": {"ash/toolNamespace": "powerpoint"}}
                for tool in [TOOL, *file_tools()]
            ]
        }
    elif method == "tools/call":
        name = params.get("name")
        if name not in (TOOL["name"], "create_presentation", "edit_copy"):
            return {**reply, "error": {"code": -32602, "message": "Unknown tool"}}
        try:
            args = params.get("arguments")
            value = read_deck(args) if name == TOOL["name"] else write_deck(name, args)
            text = json.dumps(value, ensure_ascii=False)
            failed = False
        except DeckError as error:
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
            text, failed = "Cannot read this file as an unprotected PPTX.", True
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
