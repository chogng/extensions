#!/usr/bin/env python3
"""Read slides in presentation order and write new PPTX files over MCP stdio."""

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
        "Read slide text, table rows and available object positions in points from a local PPTX. Use include_notes only for requested speaker notes. "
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
            "include_notes": {"type": "boolean", "default": False},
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


def notes_part(archive, slide):
    # Read only conventional internal notes parts. Never follow external links.
    directory, filename = posixpath.split(slide)
    rels = f"{directory}/_rels/{filename}.rels"
    if rels not in archive.namelist():
        return None
    for rel in load_xml(archive, rels).findall(REL):
        if rel.get("Type") != R + "/notesSlide":
            continue
        path = posixpath.normpath(posixpath.join("/", directory, rel.get("Target", "")))
        if rel.get("TargetMode", "Internal") != "Internal" or not re.fullmatch(
            r"/ppt/notesSlides/[^/\\]+\.xml", path
        ):
            return None
        return load_xml(archive, path[1:])
    return None


def frame(shape):
    transform = shape.find(f"{P}spPr/{A}xfrm")
    if transform is None:
        transform = shape.find(P + "xfrm")
    if transform is None:
        return {}
    offset, size = transform.find(A + "off"), transform.find(A + "ext")
    if offset is None or size is None:
        return {}
    return {
        name: round(int(node.attrib[key]) / 12700, 2)
        for name, node, key in (
            ("left", offset, "x"),
            ("top", offset, "y"),
            ("width", size, "cx"),
            ("height", size, "cy"),
        )
        if key in node.attrib
    }


def layout_issues(archive, order, index, width, height):
    """Use oriented rectangles and separating axes. Artwork may intentionally overlap."""
    tree = load_xml(archive, order[index - 1]).find(f"{P}cSld/{P}spTree")
    if tree is None or not width or not height:
        raise DeckError("Missing slide size or shape tree.")
    boxes = []
    for shape in tree:
        if shape.tag not in (
            P + "sp",
            P + "pic",
            P + "graphicFrame",
            P + "grpSp",
            P + "cxnSp",
        ):
            continue
        props = shape.find(f"*/{P}cNvPr")
        ident = (
            int(props.get("id"))
            if props is not None and props.get("id", "").isdigit()
            else None
        )
        box = frame(shape)
        if len(box) != 4 or not ident:
            yield {"kind": "unmeasured", "shapeId": ident}
            continue
        x, y, w, h = (box[key] for key in ("left", "top", "width", "height"))
        transform = shape.find(f"{P}spPr/{A}xfrm")
        if transform is None:
            transform = shape.find(P + "xfrm")
        angle = math.radians(int(transform.get("rot", 0)) / 60000)
        u, v = math.cos(angle), math.sin(angle)
        corners = [
            (x + w / 2 + dx * u - dy * v, y + h / 2 + dx * v + dy * u)
            for dx in (-w / 2, w / 2)
            for dy in (-h / 2, h / 2)
        ]
        if any(
            not (-0.01 <= a <= width + 0.01 and -0.01 <= b <= height + 0.01)
            for a, b in corners
        ):
            yield {"kind": "out_of_bounds", "shapeId": ident, **box}
        if min(w, h) <= 0:
            continue
        axes = [(u, v), (-v, u)]
        if len(boxes) >= 300:
            yield {"kind": "limit", "checked": len(boxes)}
            return
        for other, points, directions in boxes:
            for dx, dy in axes + directions:
                a = [i * dx + j * dy for i, j in corners]
                b = [i * dx + j * dy for i, j in points]
                if min(max(a), max(b)) - max(min(a), min(b)) <= 0.01:
                    break
            else:
                yield {"kind": "overlap", "shapeIds": [other, ident]}
        boxes.append((ident, corners, axes))


def passages(archive, order, include_notes, position=None):
    for index, name in enumerate(order, 1):
        if position and index != position:
            continue
        slide = load_xml(archive, name)
        shapes = slide.find(f"{P}cSld/{P}spTree")
        if slide.tag != P + "sld" or shapes is None:
            raise DeckError("Invalid slide contents.")
        page = {"slide": index, "hidden": slide.get("show", "1") in ("0", "false")}
        found = False
        background = slide.find(f"{P}cSld/{P}bg/{P}bgPr/{A}solidFill/{A}srgbClr")
        if background is not None and re.fullmatch(
            "[0-9a-fA-F]{6}", background.get("val", "")
        ):
            page["background"] = "#" + background.get("val")
        for shape in shapes:
            if shape.tag not in (P + "sp", P + "graphicFrame", P + "pic"):
                continue
            props = shape.find(f"*/{P}cNvPr")
            if props is None or not props.get("id", "").isdigit():
                raise DeckError("A shape is missing its ID.")
            location = {**page, "shapeId": int(props.get("id"))}
            location.update(frame(shape))
            if shape.tag == P + "pic":
                found = True
                yield {**location, "kind": "picture"}, ""
                continue
            chart = shape.find(
                ".//{http://schemas.openxmlformats.org/drawingml/2006/chart}chart"
            )
            if chart is not None:
                found = True
                yield {**location, "kind": "chart"}, ""
                continue
            geometry = shape.find(f"{P}spPr/{A}prstGeom")
            if geometry is not None and re.fullmatch(
                "[A-Za-z0-9]{1,64}", geometry.get("prst", "")
            ):
                location["geometry"] = geometry.get("prst")
            body = shape.find(P + "txBody")
            if body is not None:
                found = True
                yield location, shape_text(body)
            elif shape.tag == P + "sp":
                found = True
                yield location, ""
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
        if include_notes:
            notes = notes_part(archive, name)
            if notes is not None:
                for shape in notes.findall(f"{P}cSld/{P}spTree/{P}sp"):
                    if shape.find(f"{P}nvSpPr/{P}nvPr/{P}ph[@type='body']") is not None:
                        body = shape.find(P + "txBody")
                        if body is not None:
                            yield {**page, "kind": "notes"}, shape_text(body)


def outline(records):
    from itertools import groupby

    for slide, items in groupby(records, key=lambda item: item[0]["slide"]):
        for location, text in items:
            line = next((s.strip() for s in text.splitlines() if s.strip()), "")
            if line:
                break
        yield {"slide": slide, "hidden": location["hidden"]}, line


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
        order = slide_parts(archive)
        slide_count = len(order)
        size = load_xml(archive, "ppt/presentation.xml").find(P + "sldSz")
        warnings = []
        if size is not None:
            for index in range(1, min(50, slide_count) + 1):
                for issue in layout_issues(
                    archive,
                    order,
                    index,
                    int(size.get("cx")) / 12700,
                    int(size.get("cy")) / 12700,
                ):
                    warnings.append({"slide": index, **issue})
                    if len(warnings) >= 20:
                        break
                if len(warnings) >= 20:
                    break
    if source is not None:
        read_source(path, digest)
    with output.open("xb") as stream:
        stream.write(result)
    return {
        "sha256": hashlib.sha256(result).hexdigest(),
        "applied": len(args["operations"]),
        "saved": True,
        "slide_count": slide_count,
        "layout_warnings": warnings,
        "layout_truncated": len(warnings) >= 20 or slide_count > 50 or size is None,
    }


def read_tool(name, description, omit_notes=False, **fields):
    base = TOOL["inputSchema"]
    properties = {**base["properties"], **fields}
    if omit_notes:
        del properties["include_notes"]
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
        "Find a case-sensitive substring in PPTX text or table rows. Include notes only on request.",
        query={"type": "string", "minLength": 1, "maxLength": 256},
    ),
    "read_file_slide": read_tool(
        "read_file_slide",
        "Read one PPTX slide by 1-based position. Request notes only when asked.",
        slide={"type": "integer", "minimum": 1},
    ),
    "list_file_objects": read_tool(
        "list_file_objects",
        "Locate charts, pictures and tables by slide, shape ID and available bounds. Omits text and notes.",
        omit_notes=True,
    ),
    "outline_file": read_tool(
        "outline_file",
        "Show the first nonempty line per slide in shape order, including hidden slides. No notes.",
        omit_notes=True,
    ),
    "check_file_layout": read_tool(
        "check_file_layout",
        "Inspect top-level object frames for overlap and off-slide positions on one slide. Intentional layers may intersect. Check rendered text separately.",
        omit_notes=True,
        slide={"type": "integer", "minimum": 1},
    ),
    "read_file_notes": read_tool(
        "read_file_notes",
        "Extract only speaker notes when explicitly requested. Requires include_notes=true.",
        include_notes={"type": "boolean", "const": True},
    ),
}


def read_deck(args, tool):
    schema = READERS[tool]["inputSchema"]
    if (
        not isinstance(args, dict)
        or args.keys() - schema["properties"].keys()
        or not set(schema["required"]) <= args.keys()
    ):
        raise DeckError("Check the requested file tool fields.")
    query = args.get("query", "")
    if tool == "find_in_file" and (
        not isinstance(query, str) or not 1 <= len(query) <= 256
    ):
        raise DeckError("Use a search string of 1 to 256 characters.")
    include_notes = args.get("include_notes", False)
    if tool == "read_file_notes" and include_notes is not True:
        raise DeckError("Request speaker notes explicitly.")
    if type(include_notes) is not bool:
        raise DeckError("Use true or false for include_notes.")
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
    if ("expected_sha256" in args or start > 1) and (
        not isinstance(expected, str) or not re.fullmatch("[0-9a-f]{64}", expected)
    ):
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
                "masters, groups, chart data, image contents, comments and inherited layout",
                *([] if include_notes else ["notes"]),
            ],
        }
        size = load_xml(archive, "ppt/presentation.xml").find(P + "sldSz")
        if size is not None and size.get("cx") and size.get("cy"):
            result["width"] = round(int(size.get("cx")) / 12700, 2)
            result["height"] = round(int(size.get("cy")) / 12700, 2)
        index = used = 0
        slide = args.get("slide")
        if tool in ("read_file_slide", "check_file_layout") and (
            type(slide) is not int or not 1 <= slide <= len(order)
        ):
            raise DeckError("Choose an existing slide.")
        if tool == "check_file_layout":
            issues = layout_issues(
                archive, order, slide, result.get("width"), result.get("height")
            )
            for number, issue in enumerate(issues, 1):
                if number < start:
                    continue
                if len(result["blocks"]) >= limit:
                    result["next_start"] = number
                    break
                result["blocks"].append({"slide": slide, **issue})
            return result
        records = passages(archive, order, include_notes, slide)
        if tool == "outline_file":
            records = outline(records)
        for location, text in records:
            if tool == "read_file_notes" and location.get("kind") != "notes":
                continue
            if query and query not in text:
                continue
            if tool == "list_file_objects":
                if location.get("row") == 1:
                    del location["row"]
                    location["kind"] = "table"
                elif location.get("kind") not in ("chart", "picture"):
                    continue
                text = ""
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
            "serverInfo": {"name": "powerpoint-files", "version": "0.8.0"},
            "capabilities": {"tools": {}},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {
            "tools": [
                {**tool, "_meta": {"ash/toolNamespace": "powerpoint"}}
                for tool in [*READERS.values(), *file_tools()]
            ]
        }
    elif method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str) or name not in (
            *READERS,
            "create_presentation",
            "edit_copy",
        ):
            return {**reply, "error": {"code": -32602, "message": "Unknown tool"}}
        try:
            args = params.get("arguments")
            value = read_deck(args, name) if name in READERS else write_deck(name, args)
            text = json.dumps(value, ensure_ascii=False)
            failed = False
        except DeckError as error:
            text, failed = str(error), True
        except (
            OSError,
            ValueError,
            OverflowError,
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
