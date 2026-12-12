#!/usr/bin/env python3
"""Read bounded, versioned DOCX body passages over MCP stdio."""

import hashlib
import io
import json
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError

MAX_FILE = 16 * 1024 * 1024
MAX_XML = 4 * 1024 * 1024
MAX_REQUEST = 128 * 1024
MAX_TEXT = 16_000
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
TOOL = {
    "name": "docs_read",
    "description": (
        "Read main-body paragraphs and table rows from one user-selected local DOCX. "
        "For continuation, send next_start as start and the original sha256 as expected_sha256."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "minLength": 1,
                "maxLength": 4096,
                "description": "Absolute local .docx path on the tool host.",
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


class DocumentError(Exception):
    pass


def load_body(data):
    with ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        part = "word/document.xml"
        if names.count(part) != 1 or "[Content_Types].xml" not in names:
            raise DocumentError("Expected an unambiguous Word document.")
        info = archive.getinfo(part)
        if info.file_size > MAX_XML or info.compress_type not in (0, 8):
            raise DocumentError("Unsupported compression or document XML over 4 MiB.")
        xml = archive.read(info).decode("utf-8-sig")
    if "\0" in xml or "<!DOCTYPE" in xml or "<!ENTITY" in xml:
        raise DocumentError("Only UTF-8 Word XML without DTDs is supported.")
    document = ET.fromstring(xml)
    body = document.find(W + "body") if document.tag == W + "document" else None
    if body is None:
        raise DocumentError("Unsupported Word body format.")
    return body


def passage(element):
    pieces = []
    # Embedded shapes can contain their own paragraphs. Never splice those into a sentence.
    pending = [element]
    while pending:
        node = pending.pop()
        if node.tag in (
            W + "drawing",
            W + "pict",
            W + "object",
            W + "del",
            W + "moveFrom",
        ):
            continue
        pending.extend(reversed(node))
        if node.tag == W + "t":
            pieces.append(node.text or "")
        elif node.tag == W + "tab":
            pieces.append("\t")
        elif node.tag in (W + "br", W + "cr"):
            pieces.append("\n")
    return "".join(pieces)


def passages(body):
    paragraph = table = 0
    for element in body:
        if element.tag == W + "p":
            paragraph += 1
            style = element.find(f"{W}pPr/{W}pStyle")
            location = {"paragraph": paragraph}
            if style is not None:
                location["style"] = style.get(W + "val", "")[:100]
            yield location, passage(element)
        elif element.tag == W + "tbl":
            table += 1
            for row, tr in enumerate(element.findall(W + "tr"), 1):
                cells = [
                    "\n".join(passage(p) for p in cell.findall(W + "p"))
                    for cell in tr.findall(W + "tc")
                ]
                yield {"table": table, "row": row}, "\t".join(cells)


def read_document(args):
    if (
        not isinstance(args, dict)
        or args.keys() - TOOL["inputSchema"]["properties"].keys()
    ):
        raise DocumentError("Expected path and optional start, limit, expected_sha256.")
    name = args.get("path")
    if (
        not isinstance(name, str)
        or not 1 <= len(name) <= 4096
        or "\0" in name
        or name.replace("\\", "/").startswith("//")
    ):
        raise DocumentError("Select a local DOCX file.")
    path = Path(name)
    if not path.is_absolute() or path.suffix.lower() != ".docx":
        raise DocumentError("An absolute .docx path is required.")
    start, limit = args.get("start", 1), args.get("limit", 20)
    if (
        type(start) is not int
        or start < 1
        or type(limit) is not int
        or not 1 <= limit <= 50
    ):
        raise DocumentError("Use a positive start and a limit of 1 to 50.")
    expected = args.get("expected_sha256")
    if "expected_sha256" in args or start > 1:
        if not isinstance(expected, str) or not re.fullmatch("[0-9a-f]{64}", expected):
            raise DocumentError("Use the original sha256 for subsequent reads.")
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE:
        raise DocumentError("Select a regular local DOCX up to 16 MiB.")
    with path.open("rb") as source:
        data = source.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise DocumentError("The file exceeds 16 MiB.")
    digest = hashlib.sha256(data).hexdigest()
    if expected and digest != expected:
        raise DocumentError("The document changed. Restart from the first passage.")

    body = load_body(data)
    omissions = ["headers, footers, notes, comments, drawings and page layout"]
    if any(child.tag not in (W + "p", W + "tbl", W + "sectPr") for child in body):
        omissions.append("unsupported top-level content")
    if body.find(f".//{W}tc/{W}tbl") is not None:
        omissions.append("nested tables")
    if any(
        node.tag in (W + "ins", W + "del", W + "moveFrom", W + "moveTo")
        for node in body.iter()
    ):
        omissions.append("revision history (extracted text may include revisions)")
    result = {
        "sha256": digest,
        "blocks": [],
        "next_start": None,
        "omissions": omissions,
    }
    index = used = 0
    for location, text in passages(body):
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
        raise DocumentError("Start is beyond the document.")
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
            "serverInfo": {"name": "docs", "version": "0.1.0"},
            "capabilities": {"tools": {}},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [TOOL]}
    elif method == "tools/call":
        if params.get("name") != TOOL["name"]:
            return {**reply, "error": {"code": -32602, "message": "Unknown tool"}}
        try:
            text = json.dumps(
                read_document(params.get("arguments")), ensure_ascii=False
            )
            failed = False
        except DocumentError as error:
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
            text, failed = "Cannot read this file as an unprotected DOCX.", True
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
