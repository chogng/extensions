#!/usr/bin/env python3
"""Read versioned DOCX passages and produce new documents over MCP stdio."""

import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError

# The host runs packaged Python in isolated mode (-I -B). Only this signed
# package supplies the writer module. Reading never imports third-party code.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from writer import DocumentError, file_tools, render_document  # noqa: E402

MAX_FILE = 16 * 1024 * 1024
MAX_XML = 4 * 1024 * 1024
MAX_REQUEST = 128 * 1024
MAX_TEXT = 16_000
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
STATUS = {
    "name": "document_status",
    "description": (
        "Route one or more user-named Word documents before reading or editing. "
        "Use exact open names or absolute DOCX paths. live means use read_document "
        "including unsaved changes, file means use read_file. Never substitute a different file."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "documents": {
                "type": "array", "minItems": 1, "maxItems": 32,
                "items": {"type": "string", "minLength": 1, "maxLength": 4096},
            }
        },
        "required": ["documents"],
        "additionalProperties": False,
    },
    "annotations": {"readOnlyHint": True, "openWorldHint": False},
}
TOOL = {
    "name": "read_file",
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


def local_path(name):
    if (
        not isinstance(name, str)
        or not 1 <= len(name) <= 4096
        or "\0" in name
        or name.replace("\\", "/").startswith("//")
    ):
        raise DocumentError("Select a local DOCX file.")
    path = Path(name)
    if (
        not path.is_absolute()
        or path.suffix.lower() != ".docx"
        or ":" in name[len(path.drive) :]
    ):
        raise DocumentError("An absolute .docx path is required.")
    return path


def read_source(path, expected):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE:
        raise DocumentError("Select a regular local DOCX up to 16 MiB.")
    with path.open("rb") as source:
        data = source.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise DocumentError("The file exceeds 16 MiB.")
    digest = hashlib.sha256(data).hexdigest()
    if expected is not None and digest != expected:
        raise DocumentError("The document changed. Restart from the first passage.")
    return data, digest


def word_states(targets):
    if sys.platform != "win32":
        return ["closed"] * len(targets)
    # Paths are JSON data on stdin. Only the packaged script is executable.
    script = Path(__file__).with_name("targets.ps1").read_text(encoding="utf8")
    script += """
    $request = ConvertFrom-Json -InputObject ([Console]::ReadLine())
    foreach ($target in $request.documents) {
        [Console]::WriteLine((Find-WordDocument $target).state)
    }
    """
    try:
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        result = subprocess.run(
            [str(shell), "-NoProfile", "-NonInteractive", "-STA", "-Command", script],
            input=(json.dumps({"documents": targets}) + "\n").encode(),
            capture_output=True, timeout=10, check=True, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        states = result.stdout.decode().splitlines()
        if len(states) == len(targets):
            return states
    except (KeyError, OSError, subprocess.SubprocessError, UnicodeError):
        pass
    return ["unknown"] * len(targets)


def document_status(args):
    targets = args.get("documents") if isinstance(args, dict) else None
    if (
        not isinstance(targets, list) or args.keys() != {"documents"}
        or not 1 <= len(targets) <= 32
        or any(not isinstance(t, str) or not t.strip() or len(t) > 4096
               or re.search(r"[\x00-\x1f\ud800-\udfff]", t) for t in targets)
    ):
        raise DocumentError("Specify 1–32 exact document names or local DOCX paths.")
    items = []
    for target, state in zip(targets, word_states(targets)):
        if state == "closed":
            state = "needs_path"
            if Path(target).is_absolute():
                try:
                    path = local_path(target)
                    state = "file" if path.is_file() and not path.is_symlink() else "missing"
                except (DocumentError, OSError):
                    state = "unknown"
        items.append({"document": target, "state": state})
    return {"documents": items}


def replace_closed_file(path, digest, result):
    # Stage on the same volume. Recheck the live state and disk revision before committing.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        staged = Path(stream.name)
        try:
            stream.write(result)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            staged.unlink(missing_ok=True)
            raise
    try:
        if word_states([str(path)]) != ["closed"]:
            raise DocumentError("Cannot confirm this file is closed. Check document_status again.")
        if path.stat().st_nlink != 1 or not os.access(path, os.W_OK):
            raise DocumentError("The source must be a writable file with one link.")
        read_source(path, digest)
        os.chmod(staged, path.stat().st_mode)
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def write_document(name, args):
    required = {"operations"}
    if name != "edit_file":
        required.add("output")
    if name != "create_document":
        required |= {"path", "expected_sha256"}
    if not isinstance(args, dict) or args.keys() != required:
        raise DocumentError("Check required fields for the requested file operation.")
    output = local_path(args["path"] if name == "edit_file" else args["output"])
    if name != "edit_file" and (output.exists() or output.is_symlink()):
        raise DocumentError(
            "Choose a new output file. Existing files cannot be replaced."
        )
    source = None
    if name != "create_document":
        if not isinstance(args["expected_sha256"], str) or not re.fullmatch(
            "[0-9a-f]{64}", args["expected_sha256"]
        ):
            raise DocumentError("Read the original DOCX and supply its sha256.")
        path = local_path(args["path"])
        source, digest = read_source(path, args["expected_sha256"])
        load_body(source)
    result = render_document(source, args["operations"])
    if len(result) > MAX_FILE:
        raise DocumentError("The generated document exceeds 16 MiB.")
    load_body(result)
    if name == "edit_file":
        replace_closed_file(path, digest, result)
    else:
        if source is not None:
            read_source(path, digest)
        with output.open("xb") as stream:
            stream.write(result)
    return {
        "sha256": hashlib.sha256(result).hexdigest(),
        "applied": len(args["operations"]),
        "saved": True,
    }


def read_tool(name, description, **fields):
    base = TOOL["inputSchema"]
    properties = {**base["properties"], **fields}
    description += " Continue with next_start as start and sha256 as expected_sha256."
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
        "Search DOCX body paragraphs and table rows for a case-sensitive substring.",
        query={"type": "string", "minLength": 1, "maxLength": 256},
    ),
    "list_file_headings": read_tool(
        "list_file_headings", "List body paragraphs styled Heading1 through Heading9."
    ),
    "read_file_table": read_tool(
        "read_file_table",
        "Read rows of one top-level DOCX table by 1-based number.",
        table={"type": "integer", "minimum": 1},
    ),
    "list_file_tables": read_tool(
        "list_file_tables",
        "List first rows and row counts of nonempty top-level tables.",
    ),
    "read_file_section": read_tool(
        "read_file_section",
        "Read a heading paragraph and its section including nested headings and tables.",
        paragraph={"type": "integer", "minimum": 1},
    ),
}


def read_file(args, tool):
    schema = READERS[tool]["inputSchema"]
    if (
        not isinstance(args, dict)
        or args.keys() - schema["properties"].keys()
        or not set(schema["required"]) <= args.keys()
    ):
        raise DocumentError("Check the requested file tool fields.")
    query = args.get("query", "")
    if tool == "find_in_file" and (
        not isinstance(query, str) or not 1 <= len(query) <= 256
    ):
        raise DocumentError("Use a search string of 1 to 256 characters.")
    path = local_path(args.get("path"))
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
    data, digest = read_source(path, expected)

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
    table = args.get("table")
    if tool == "read_file_table" and (
        type(table) is not int or not 1 <= table <= len(body.findall(W + "tbl"))
    ):
        raise DocumentError("Choose an existing top-level table.")
    index = used = 0
    target = args.get("paragraph")
    level = None
    if tool == "read_file_section" and (type(target) is not int or target < 1):
        raise DocumentError("Choose a heading paragraph from list_file_headings.")
    tables = body.findall(W + "tbl") if tool == "list_file_tables" else []
    for location, text in passages(body):
        if tool == "list_file_tables":
            if location.get("row") != 1:
                continue
            location["rows"] = len(tables[location["table"] - 1].findall(W + "tr"))
        if tool == "read_file_section":
            heading = re.fullmatch(r"Heading([1-9])", location.get("style", ""), re.I)
            if level is None:
                if location.get("paragraph") != target or not heading:
                    continue
                level = int(heading[1])
            elif heading and int(heading[1]) <= level:
                break
        if table and location.get("table") != table:
            continue
        if tool == "list_file_headings" and not re.fullmatch(
            r"Heading[1-9]", location.get("style", ""), re.I
        ):
            continue
        if query and query not in text:
            continue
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
    if tool == "read_file_section" and level is None:
        raise DocumentError("Choose a heading paragraph from list_file_headings.")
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
            "serverInfo": {"name": "word-files", "version": "0.12.1"},
            "capabilities": {"tools": {}},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {
            "tools": [
                {**tool, "_meta": {"ash/toolNamespace": "word"}}
                for tool in [*READERS.values(), STATUS, *file_tools()]
            ]
        }
    elif method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str) or name not in (
            *READERS,
            "document_status",
            "create_document",
            "edit_copy",
            "edit_file",
        ):
            return {**reply, "error": {"code": -32602, "message": "Unknown tool"}}
        try:
            args = params.get("arguments")
            if name == "document_status":
                value = document_status(args)
            elif name in READERS:
                value = read_file(args, name)
            else:
                value = write_document(name, args)
            text = json.dumps(value, ensure_ascii=False)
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
