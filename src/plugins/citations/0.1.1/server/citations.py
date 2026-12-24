#!/usr/bin/env python3
"""Offline text citations in a new DOCX, preserving unrelated package parts."""
import hashlib
import io
import re
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.dom import minidom
from xml.parsers.expat import ExpatError

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from protocol import serve, tool

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
PART = "word/document.xml"


def field(description, limit=512):
    return {"type": "string", "minLength": 1, "maxLength": limit, "description": description}


SOURCE = {
    "authors": field("Author line for the reference list, in publication order."),
    "label": field("Short in-text author name, e.g. Chen et al.", 128),
    "year": field("Publication year, optionally with a letter suffix.", 5),
    "title": field("Published title.", 1500),
    "publication": field("Journal or publisher, volume, issue and pages."),
    "doi": field("DOI beginning with 10."),
}
TARGET = {
    "path": field("Absolute path of the selected saved DOCX.", 4096),
    "passage": field("Exact unique substring in one body paragraph.", 1500),
    "heading": field("Reference list heading, defaults to References or 参考文献.", 100),
}
REQUIRED = ["authors", "label", "year", "title"]
DRAFT = {
    "anchor": field("Exact unique text after which to insert the citation in the bound draft.", 1500),
    "list_state": {"type": "string", "enum": ["new", "append", "listed"], "maxLength": 6,
                   "description": "New list, existing final list or exact entry already listed."},
    "heading": TARGET["heading"],
}
TOOLS = [
    tool("format_reference", "Format editable citation and bibliography text for Docs. Optionally prepare a single batch of native edits.", {**SOURCE, **DRAFT}, REQUIRED),
    tool("inspect_docx", "Check a unique paragraph and get its file version.", TARGET, ["path", "passage"]),
    tool("insert_citation", "Write a new DOCX with a paragraph citation and reference list entry.",
         {**SOURCE, **TARGET, "expected_sha256": field("Version from inspect_docx.", 64)},
         REQUIRED + ["path", "passage", "expected_sha256"], writes=True),
]


def formatted(args):
    if not re.fullmatch(r"[0-9]{4}[a-z]?", args["year"]):
        raise ValueError("Supply a four-digit year and optional letter.")
    parts = [args["authors"], "(" + args["year"] + ")", args["title"], args.get("publication", "")]
    entry = " ".join(s if s.endswith((".", "?", "!", "。")) else s + "." for s in parts if s)
    if "doi" in args:
        if not re.fullmatch(r"10\.[0-9]{4,9}/\S+", args["doi"]):
            raise ValueError("Supply a bare DOI.")
        entry += " https://doi.org/" + args["doi"]
    return {"citation": f"({args['label']}, {args['year']})", "entry": entry}


def body_nodes(body, tag):
    return [n for n in body.childNodes if n.namespaceURI == W and n.localName == tag]


def text(node):
    return "".join(c.data for t in node.getElementsByTagNameNS(W, "t")
                   for c in t.childNodes if c.nodeType == c.TEXT_NODE)


def edit(xml, args, write):
    if b"<!DOCTYPE" in xml.upper() or b"\0" in xml:
        raise ValueError("Expected DOCX XML in UTF-8 without a DTD.")
    doc = minidom.parseString(xml)
    bodies = body_nodes(doc.documentElement, "body")
    if len(bodies) != 1:
        raise ValueError("Expected a Word document body.")
    body = bodies[0]
    paragraphs = body_nodes(body, "p")
    values = [text(p) for p in paragraphs]
    headings = [args["heading"]] if "heading" in args else ["References", "参考文献"]
    indices = [i for i, value in enumerate(values) if value.strip() in headings]
    if len(indices) > 1:
        raise ValueError("Multiple reference lists. Specify a unique heading.")
    end = indices[0] if indices else len(values)
    matches = [i for i in range(end) if args["passage"] in values[i]]
    if len(matches) != 1:
        raise ValueError("Expected exactly one matching body paragraph.")
    i = matches[0]
    heading = values[end].strip() if indices else headings[0]
    result = {"paragraph": i + 1, "excerpt": values[i][:2000], "heading": heading}
    if not write:
        return result, None
    result.update(formatted(args))
    if result["citation"] in "\n".join(values[:end]) and result["entry"] not in values[end:]:
        raise ValueError("Citation already present with a different or missing entry. Check the source.")
    prefix = body.prefix + ":" if body.prefix else ""

    def append_run(p, value):
        run = doc.createElementNS(W, prefix + "r")
        node = doc.createElementNS(W, prefix + "t")
        node.setAttribute("xml:space", "preserve")
        node.appendChild(doc.createTextNode(value))
        run.appendChild(node)
        p.appendChild(run)

    if result["citation"] not in values[i]:
        append_run(paragraphs[i], " " + result["citation"])
    elif result["entry"] in values[end:]:
        raise ValueError("Citation and entry already present.")
    result["added_entry"] = result["entry"] not in values[end:]
    if result["added_entry"]:
        sections = body_nodes(body, "sectPr")
        for value in ([result["entry"]] if indices else [heading, result["entry"]]):
            p = doc.createElementNS(W, prefix + "p")
            append_run(p, value)
            body.insertBefore(p, sections[0] if sections else None)
    return result, doc.toxml(encoding="utf-8")


def invoke(name, args):
    if name == "format_reference":
        result = formatted(args)
        if "anchor" in args or "list_state" in args:
            if "anchor" not in args or "list_state" not in args:
                raise ValueError("Provide both anchor and list_state after reading the draft.")
            if result["citation"] in args["anchor"]:
                raise ValueError("Citation already present.")
            result["edits"] = [{"type": "replace", "old": args["anchor"],
                                "text": args["anchor"] + " " + result["citation"]}]
            if args["list_state"] != "listed":
                heading = args.get("heading", "References") + "\n" if args["list_state"] == "new" else ""
                result["edits"].append({"type": "append", "text": "\n" + heading + result["entry"]})
        return result
    path = Path(args["path"])
    if not path.is_absolute() or path.suffix.lower() != ".docx" or not path.is_file():
        raise ValueError("Select a saved DOCX by absolute path.")
    with path.open("rb") as source:
        data = source.read(32 * 1024 * 1024 + 1)
    if len(data) > 32 * 1024 * 1024:
        raise ValueError("DOCX exceeds 32 MiB.")
    digest = hashlib.sha256(data).hexdigest()
    write = name == "insert_citation"
    if write and args["expected_sha256"] != digest:
        raise ValueError("Document changed. Inspect again.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = archive.namelist()
            if (PART not in names or "[Content_Types].xml" not in names or len(set(names)) != len(names)
                    or len(names) > 4096 or archive.getinfo(PART).file_size > 8 * 1024**2
                    or sum(i.file_size for i in archive.infolist()) > 128 * 1024**2
                    or any(n.lower().startswith("_xmlsignatures/") for n in names)):
                raise ValueError("Unsupported, signed or oversized DOCX.")
            result, xml = edit(archive.read(PART), args, write)
            result["sha256"] = digest
            if not write:
                return result
            output = io.BytesIO()
            with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as target:
                for item in archive.infolist():
                    target.writestr(item.filename, xml if item.filename == PART else archive.read(item))
            with zipfile.ZipFile(output) as check:
                if check.testzip() or text(minidom.parseString(check.read(PART))).find(result["entry"]) < 0:
                    raise ValueError("Unable to verify citation output.")
    except (zipfile.BadZipFile, ExpatError, RuntimeError, RecursionError) as exc:
        raise ValueError("Cannot read this DOCX.") from exc
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.stem[:48] + "-cited-",
                                     suffix=".docx", delete=False) as copy:
        try:
            copy.write(output.getbuffer())
            copy.flush()
        except BaseException:
            Path(copy.name).unlink(missing_ok=True)
            raise
    return {**result, "path": copy.name}


if __name__ == "__main__":
    serve("citations", TOOLS, invoke)
