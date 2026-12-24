#!/usr/bin/env python3
"""Managed, snapshot-only PDF tools. Only Ash publishes a destination."""

import hashlib
import io
import json
import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parent))

MAX_BYTES = 64 * 1024 * 1024
MAX_PAGES = 2000
MAX_REQUEST = 512 * 1024
VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")


class Invalid(Exception):
    pass


def obj(**fields):
    return dict(
        type="object",
        properties=fields,
        required=list(fields),
        additionalProperties=False,
    )


def array(items, minimum, maximum):
    return dict(type="array", items=items, minItems=minimum, maxItems=maximum)


def string(limit=4096):
    return dict(type="string", minLength=1, maxLength=limit)


def variant(name, **fields):
    return obj(kind={"const": name}, **fields)


def tool(name, description, schema, read=False):
    return dict(
        name=name,
        description=description,
        inputSchema=schema,
        annotations=dict(readOnlyHint=read, destructiveHint=False, openWorldHint=False),
        _meta={"ash/toolNamespace": "pdf"},
    )


DIGEST = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
PAGE = {"type": "integer", "minimum": 1, "maximum": MAX_PAGES}
SOURCE = obj(path=string(), expected_sha256=DIGEST)
BLOCK = {
    "oneOf": [
        variant("heading", text=string(300)),
        variant("paragraph", text=string(12000)),
        variant("page_break"),
        variant(
            "table",
            rows=array(array({"type": "string", "maxLength": 500}, 2, 10), 2, 200),
        ),
    ]
}
TOOLS = [
    tool(
        "extract_tables",
        "Extract candidate text tables on one saved physical PDF page. Returns rows, blank cells and detection method. Check the page image for accuracy. For scans use ocr and verify cell locations visually.",
        obj(
            path=string(),
            expected_sha256={"oneOf": [DIGEST, {"type": "null"}]},
            page=PAGE,
        ),
        True,
    ),
    tool(
        "merge",
        "Combine 2–32 saved PDFs in source_files order into one new PDF at path. Read each revision first.",
        obj(path=string(), source_files=array(SOURCE, 2, 32)),
    ),
    tool(
        "split",
        "Write a new PDF at path containing the listed distinct 1-based pages in order. Repeat with new paths for separate parts.",
        obj(
            path=string(),
            source_files=array(SOURCE, 1, 1),
            pages=array(PAGE, 1, MAX_PAGES),
        ),
    ),
    tool(
        "rotate",
        "Rotate selected 1-based pages clockwise in a new PDF at path. Empty pages means all. Preserve page order.",
        obj(
            path=string(),
            source_files=array(SOURCE, 1, 1),
            pages=array(PAGE, 0, MAX_PAGES),
            degrees={"enum": [90, 180, 270], "type": "integer"},
        ),
    ),
    tool(
        "create",
        "Generate a new PDF at path from plain headings, paragraphs, tables with a header row and page breaks. Supply empty source_files.",
        obj(
            path=string(),
            source_files=array(SOURCE, 0, 0),
            title=string(240),
            paper={"enum": ["A4", "Letter"]},
            blocks=array(BLOCK, 1, 200),
        ),
    ),
]
BY_NAME = {t["name"]: t for t in TOOLS}


def valid(rule, v):
    if "oneOf" in rule:
        return any(valid(r, v) for r in rule["oneOf"])
    if "const" in rule:
        return v == rule["const"]
    if "enum" in rule and v not in rule["enum"]:
        return False
    kind = rule.get("type")
    if kind == "object":
        return (
            isinstance(v, dict)
            and v.keys() == rule["properties"].keys()
            and all(valid(r, v[k]) for k, r in rule["properties"].items())
        )
    if kind == "array":
        return (
            isinstance(v, list)
            and rule["minItems"] <= len(v) <= rule["maxItems"]
            and all(valid(rule["items"], item) for item in v)
        )
    if kind == "string":
        return (
            isinstance(v, str)
            and rule.get("minLength", 0) <= len(v) <= rule.get("maxLength", 4096)
            and not re.search(r"[\x00-\x08\x0b-\x1f\ud800-\udfff]", v)
            and ("pattern" not in rule or re.fullmatch(rule["pattern"], v))
        )
    if kind == "integer":
        return type(v) is int and rule.get("minimum", 1) <= v <= rule.get(
            "maximum", MAX_PAGES
        )
    return v is None if kind == "null" else "enum" in rule


def inputs(name, args, context):
    read = name == "extract_tables"
    slot = Path(args["path"])
    root = slot.parent
    if not (
        slot.is_absolute()
        and root.name.startswith("ash-file-tool-")
        and slot.name == ("input" if read else "output")
        and context
        == {"version": 1 if read else 2, "output": None if read else str(slot)}
    ):
        raise Invalid("Use an authorized Ash file snapshot or a new output slot.")
    sources = [args] if read else args["source_files"]
    remaining = MAX_BYTES
    for index, item in enumerate(sources):
        entry = root / ("input" if read else f"input-{index}")
        if Path(item["path"]) != entry or entry.is_symlink() or not entry.is_file():
            raise Invalid("Invalid PDF snapshot.")
        with entry.open("rb") as stream:
            data = stream.read(remaining + 1)
        remaining -= len(data)
        if remaining < 0 or not data.startswith(b"%PDF-"):
            raise Invalid("Use PDFs totaling at most 64 MiB.")
        digest = hashlib.sha256(data).hexdigest()
        if item["expected_sha256"] not in (digest, None):
            raise Invalid(f"Source {index + 1} changed. Read it again.")
        yield data, digest


def reader(data):
    from pypdf import PdfReader

    doc = PdfReader(io.BytesIO(data), strict=True)
    if doc.is_encrypted:
        raise Invalid("Encrypted PDFs are unsupported.")
    if not 1 <= len(doc.pages) <= MAX_PAGES:
        raise Invalid("Use a PDF with 1–2000 pages.")
    return doc


class LimitedOutput(io.BytesIO):
    def write(self, buf):
        if self.tell() + len(buf) > MAX_BYTES:
            raise Invalid("The generated PDF exceeds 64 MiB.")
        return super().write(buf)


def compose(name, args, sources, output):
    from pypdf import PdfWriter

    writer = PdfWriter()
    count = 0
    for data, _ in sources:
        doc = reader(data)
        if "/Perms" in doc.root_object or "/AcroForm" in doc.root_object:
            raise Invalid(
                "Page operations cannot preserve forms or digital signatures. Use a flattened copy."
            )
        pages = args.get("pages", [])
        if len(set(pages)) != len(pages) or any(p > len(doc.pages) for p in pages):
            raise Invalid("Select distinct physical pages within the source PDF.")
        selection = (
            [n - 1 for n in pages] if name == "split" else list(range(len(doc.pages)))
        )
        count += len(selection)
        if count > MAX_PAGES:
            raise Invalid("Output exceeds 2000 pages.")
        if name == "rotate":
            for n in pages or range(1, len(doc.pages) + 1):
                page = doc.pages[n - 1]
                page.rotation = (page.rotation + args["degrees"]) % 360
        writer.append(doc, pages=selection, import_outline=False)
    writer.write(output)
    return count


def generate(args, output):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.platypus import (
        SimpleDocTemplate,
        Paragraph,
        PageBreak,
        LongTable,
        TableStyle,
    )

    font = "STSong-Light"
    if font not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(UnicodeCIDFont(font))
    doc = SimpleDocTemplate(
        output,
        pagesize=A4 if args["paper"] == "A4" else letter,
        leftMargin=42,
        rightMargin=42,
        topMargin=48,
        bottomMargin=54,
        title=args["title"],
    )

    def paragraph(text, size=11, heading=False, header=False):
        # All text is literal. No markup, file references or remote assets.
        cjk = any(ord(c) > 255 for c in text)
        style = ParagraphStyle(
            "body",
            fontName=font
            if cjk
            else ("Helvetica-Bold" if heading or header else "Helvetica"),
            fontSize=size,
            leading=size * 1.45,
            wordWrap="CJK" if cjk else None,
            textColor=colors.white if header else colors.HexColor("#182f47"),
            spaceAfter=9 if size >= 11 else 0,
        )
        return Paragraph(escape(text).replace("\n", "<br/>"), style)

    story = [paragraph(args["title"], 21, True)]
    for item in args["blocks"]:
        kind = item["kind"]
        if kind == "page_break":
            if len(story) == 1 or isinstance(story[-1], PageBreak):
                raise Invalid("Place page breaks between content blocks.")
            story.append(PageBreak())
        elif kind == "table":
            rows = item["rows"]
            cols = len(rows[0])
            if any(len(r) != cols for r in rows):
                raise Invalid("Use a rectangular table with a header row.")
            cells = [
                [paragraph(t, 9, header=i == 0) for t in row]
                for i, row in enumerate(rows)
            ]
            story.append(
                LongTable(
                    cells,
                    colWidths=[(doc.width - 12) / cols] * cols,
                    repeatRows=1,
                    spaceAfter=12,
                    style=TableStyle(
                        [
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#244866")),
                            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#9fb0c1")),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            (
                                "ROWBACKGROUNDS",
                                (0, 1),
                                (-1, -1),
                                [colors.white, colors.HexColor("#eef4f9")],
                            ),
                        ]
                    ),
                )
            )
        else:
            heading = kind == "heading"
            story.append(paragraph(item["text"], 15 if heading else 11, heading))
    if isinstance(story[-1], PageBreak):
        raise Invalid("Remove the trailing page break.")

    def footer(canvas, document):
        canvas.setFont("Helvetica", 9)
        canvas.drawRightString(document.pagesize[0] - 48, 26, str(document.page))

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return doc.page


def invoke(name, args, context):
    if not valid(BY_NAME[name]["inputSchema"], args):
        raise Invalid(
            "Check the required fields, source hashes, pages and operation limits."
        )
    sources = list(inputs(name, args, context))
    if name == "extract_tables":
        from tables import extract

        data, digest = sources[0]
        doc = reader(data)
        if args["page"] > len(doc.pages):
            raise Invalid("Page outside PDF.")
        return {
            "sha256": digest,
            "page": args["page"],
            "page_count": len(doc.pages),
            **extract(doc.pages[args["page"] - 1]),
        }
    output = LimitedOutput()
    count = (
        generate(args, output)
        if name == "create"
        else compose(name, args, sources, output)
    )
    data = output.getvalue()
    if len(reader(data).pages) != count:
        raise Invalid("Unable to verify the saved page count.")
    with Path(args["path"]).open("xb") as stream:
        stream.write(data)
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "page_count": count,
        "bytes": len(data),
    }


def handle(request):
    if not isinstance(request, dict) or "id" not in request:
        return None
    params = request.get("params") or {}
    method = request.get("method")
    result = {}
    if request.get("jsonrpc") != "2.0" or not isinstance(params, dict):
        return {"error": {"code": -32600, "message": "Invalid request"}}
    if method == "initialize":
        version = params.get("protocolVersion")
        result = {
            "protocolVersion": version if version in VERSIONS else VERSIONS[0],
            "serverInfo": {"name": "pdf-files", "version": "0.2.0"},
            "capabilities": {"tools": {}},
        }
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str) or name not in BY_NAME:
            return {"error": {"code": -32602, "message": "Unknown PDF operation"}}
        try:
            meta = params.get("_meta")
            value = invoke(
                name,
                params.get("arguments"),
                meta.get("ash/file") if isinstance(meta, dict) else None,
            )
            text = json.dumps(value, ensure_ascii=False)
            failed = False
        except Invalid as error:
            text, failed = str(error), True
        except Exception:
            text, failed = (
                "Cannot process the PDF. Check the file, page layout and plugin dependencies.",
                True,
            )
        result = {"content": [{"type": "text", "text": text}], "isError": failed}
    elif method != "ping":
        return {"error": {"code": -32601, "message": "Unknown method"}}
    return {"result": result}


if __name__ == "__main__":
    while line := sys.stdin.buffer.readline(MAX_REQUEST + 1):
        request_id = None
        try:
            if len(line) > MAX_REQUEST:
                while line and not line.endswith(b"\n"):
                    line = sys.stdin.buffer.readline(MAX_REQUEST + 1)
                raise ValueError()
            request = json.loads(line)
            request_id = request.get("id") if isinstance(request, dict) else None
            reply = handle(request)
            if reply is None:
                continue
        except (ValueError, RecursionError, UnicodeError):
            reply = {
                "error": {
                    "code": -32700,
                    "message": "Invalid or excessive JSON request",
                }
            }
        print(json.dumps({"jsonrpc": "2.0", "id": request_id, **reply}), flush=True)
