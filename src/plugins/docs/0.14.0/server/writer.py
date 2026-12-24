"""Render validated DOCX edits in memory without external resources."""

import base64
import io
import re
from copy import deepcopy
from importlib.util import find_spec
from zipfile import ZipFile


class DocumentError(Exception):
    pass


INDEX = {"type": "integer", "minimum": 1}
TEXT = {"type": "string", "maxLength": 16000}
TARGET = {**TEXT, "minLength": 1}
LEVEL = {"type": "integer", "minimum": 0, "maximum": 9}
BOOL = {"type": "boolean"}
FORMAT = {
    "bold": BOOL,
    "italic": BOOL,
    "underline": BOOL,
    "font": TARGET,
    "size": {"type": "integer", "minimum": 1, "maximum": 1638},
    "color": {"type": "string", "pattern": "^#[a-fA-F0-9]{6}$"},
}
ROWS = {
    "type": "array",
    "minItems": 1,
    "maxItems": 50,
    "items": {"type": "array", "items": TEXT, "minItems": 1, "maxItems": 20},
}
# Required and optional arguments for each operation, in execution order.
SPACING = {"type": "integer", "minimum": 0, "maximum": 1584}
INDENT = {**SPACING, "maximum": 360}
OPERATIONS = {
    "insertImage": (
        {
            "png": {
                "type": "string",
                "maxLength": 122880,
                "pattern": "^iVBORw0KGgo[A-Za-z0-9+/]+={0,2}$",
            },
            "width": {"type": "integer", "minimum": 1, "maximum": 1584},
            "alt": {**TARGET, "maxLength": 512},
        },
        {
            "after": TARGET,
            "caption": TARGET,
            "align": {"type": "string", "enum": ["left", "center", "right"]},
        },
    ),
    "setPageLayout": (
        {
            "section": INDEX,
            "orientation": {"type": "string", "enum": ["portrait", "landscape"]},
            "paper": {"type": "string", "enum": ["A4", "Letter"]},
            **{side: INDENT for side in ("top", "right", "bottom", "left")},
        },
        {},
    ),
    "pageBreak": ({}, {}),
    "appendList": (
        {
            "items": {**ROWS, "items": TARGET},
            "style": {"type": "string", "enum": ["bullet", "number"]},
        },
        {},
    ),
    "insertParagraph": (
        {
            "target": TARGET,
            "position": {"type": "string", "enum": ["before", "after"]},
            "text": {**TARGET, "pattern": r"^[^\r\n]+$"},
        },
        {},
    ),
    "formatParagraph": (
        {"target": TARGET},
        {
            "align": {"type": "string", "enum": ["left", "center", "right", "justify"]},
            "spaceBefore": SPACING,
            "spaceAfter": SPACING,
            "lineSpacingPercent": {"type": "integer", "minimum": 50, "maximum": 500},
            "rightIndent": INDENT,
            "leftIndent": INDENT,
            "firstLineIndent": INDENT,
        },
    ),
    "setPagination": (
        {"target": TARGET},
        {
            "widowControl": BOOL,
            "pageBreakBefore": BOOL,
            "keepTogether": BOOL,
            "keepWithNext": BOOL,
        },
    ),
    "highlightText": (
        {
            "target": TARGET,
            "color": {
                "type": "string",
                "enum": ["yellow", "green", "cyan", "pink", "none"],
            },
        },
        {},
    ),
    "setTableHeader": ({"table": INDEX, "enabled": BOOL}, {}),
    "shadeCell": (
        {"table": INDEX, "row": INDEX, "column": INDEX, "color": FORMAT["color"]},
        {},
    ),
    "append": ({"text": TEXT}, {"level": LEVEL}),
    "replace": ({"target": TARGET, "text": TEXT}, {}),
    "style": ({"target": TARGET, "level": LEVEL}, {}),
    "format": ({"target": TARGET}, FORMAT),
    "comment": ({"target": TARGET, "text": TARGET}, {}),
    "insertTable": ({"rows": ROWS}, {}),
    "setCell": ({"table": INDEX, "row": INDEX, "column": INDEX, "text": TEXT}, {}),
    "header": ({"section": INDEX, "text": TEXT}, {}),
    "footer": ({"section": INDEX, "text": TEXT}, {}),
}


def file_tools():
    if find_spec("docx") is None:
        return []
    variants = []
    for name, (required, optional) in OPERATIONS.items():
        variants.append(
            {
                "type": "object",
                "additionalProperties": False,
                "properties": {"type": {"const": name}, **required, **optional},
                "required": ["type", *required],
            }
        )
    tools = []
    for name in ("create_document", "edit_copy", "edit_file"):
        fields = {
            "output": {
                "type": "string",
                "description": "New absolute local .docx path.",
            },
            "operations": {
                "type": "array",
                "minItems": 1,
                "maxItems": 100,
                "items": {"oneOf": variants},
            },
        }
        if name == "edit_file":
            del fields["output"]
        if name != "create_document":
            fields.update(
                path={"type": "string"},
                expected_sha256={"type": "string", "pattern": "^[0-9a-f]{64}$"},
            )
        tools.append(
            {
                "name": name,
                "description": (
                    (
                        "Create a new DOCX. Never overwrite. "
                        if name == "create_document"
                        else "Edit a separate DOCX copy using the sha256 from read_file. Never overwrite. "
                        if name == "edit_copy"
                        else "Replace the specified closed DOCX in place only when requested. Check document_status and read_file first. Supply its sha256. "
                    )
                    + "Apply operations sequentially. Use unique text targets in simple body paragraphs, "
                    "1-based indexes, level 0 for Normal and 1–9 for headings. Insert a base64 PNG up to 90 KiB with width in points and alt text."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": fields,
                    "required": list(fields),
                    "additionalProperties": False,
                },
                "annotations": {
                    "readOnlyHint": False,
                    "destructiveHint": name == "edit_file",
                    "openWorldHint": False,
                },
            }
        )
    return tools


def valid_value(value, rule):
    if "enum" in rule:
        return value in rule["enum"]
    if rule["type"] == "string":
        return (
            type(value) is str
            and rule.get("minLength", 0) <= len(value) <= rule.get("maxLength", 16000)
            and not re.search(r"[\x00-\x08\x0b-\x1f\ud800-\udfff]", value)
            and ("pattern" not in rule or re.fullmatch(rule["pattern"], value))
        )
    if rule["type"] == "array":
        return (
            type(value) is list
            and rule["minItems"] <= len(value) <= rule["maxItems"]
            and all(valid_value(item, rule["items"]) for item in value)
        )
    if rule["type"] == "boolean":
        return type(value) is bool
    return type(value) is int and rule["minimum"] <= value <= rule.get("maximum", 65535)


def validate_edit(edit):
    if (
        not isinstance(edit, dict)
        or not isinstance(edit.get("type"), str)
        or edit["type"] not in OPERATIONS
    ):
        raise DocumentError("Unsupported DOCX operation.")
    required, optional = OPERATIONS[edit["type"]]
    rules = required | optional
    if (
        not required.keys() <= edit.keys()
        or edit.keys() - rules.keys() - {"type"}
        or (
            edit["type"] in ("format", "formatParagraph", "setPagination")
            and not optional.keys() & edit.keys()
        )
        or not all(
            valid_value(edit[key], rules[key]) for key in rules.keys() & edit.keys()
        )
    ):
        raise DocumentError("Check DOCX operation fields and value types.")


def check_package(data):
    with ZipFile(io.BytesIO(data)) as archive:
        parts = archive.infolist()
        names = archive.namelist()
        if (
            len(parts) > 2048
            or len(set(names)) != len(parts)
            or sum(item.file_size for item in parts) > 64 * 1024 * 1024
        ):
            raise DocumentError("Unsupported or oversized DOCX package.")
        for item in parts:
            name = item.filename.lower()
            if "_xmlsignatures/" in name or "vbaproject" in name:
                raise DocumentError("Signed or macro-enabled files are not editable.")
            if name.endswith((".xml", ".rels")):
                xml = archive.read(item)
                if b"\0" in xml or b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
                    raise DocumentError("Unsupported DOCX XML.")
        return set(names)


def plain(paragraph):
    from docx.oxml.ns import qn

    return all(child.tag in (qn("w:pPr"), qn("w:r")) for child in paragraph._p) and all(
        child.tag in (qn("w:rPr"), qn("w:t"))
        for run in paragraph.runs
        for child in run._r
    )


def select(doc, target):
    """Split just the two boundary runs, retaining all original run properties."""
    from docx.text.run import Run

    found = [p for p in doc.paragraphs if target in p.text]
    if (
        len(found) != 1
        or found[0].text.find(target) != found[0].text.rfind(target)
        or not plain(found[0])
    ):
        raise DocumentError("Select a unique phrase in one plain body paragraph.")
    paragraph = found[0]
    start = paragraph.text.index(target)
    end = start + len(target)
    selected = []
    pos = 0
    for run in paragraph.runs:
        value = run.text
        left, right = max(0, start - pos), min(len(value), end - pos)
        pos += len(value)
        if left >= right:
            continue
        if left:
            prefix = deepcopy(run._r)
            run._r.addprevious(prefix)
            Run(prefix, paragraph).text = value[:left]
        if right < len(value):
            suffix = deepcopy(run._r)
            run._r.addnext(suffix)
            Run(suffix, paragraph).text = value[right:]
        run.text = value[left:right]
        selected.append(run)
    if not selected:
        raise DocumentError("The target is not editable.")
    return paragraph, selected


def apply(doc, op):
    from docx.shared import Pt, RGBColor
    from docx.oxml.ns import qn

    kind = op["type"]
    if kind == "setPageLayout":
        from docx.enum.section import WD_ORIENT
        from docx.shared import Mm

        section = doc.sections[op["section"] - 1]
        width, height = (
            (Mm(210), Mm(297)) if op["paper"] == "A4" else (Pt(612), Pt(792))
        )
        landscape = op["orientation"] == "landscape"
        if landscape:
            width, height = height, width
        if min(
            width - Pt(op["left"] + op["right"]), height - Pt(op["top"] + op["bottom"])
        ) < Pt(36):
            raise DocumentError("Leave at least 36 points of usable width and height.")
        section.orientation = WD_ORIENT.LANDSCAPE if landscape else WD_ORIENT.PORTRAIT
        section.page_width, section.page_height = width, height
        for side in ("top", "right", "bottom", "left"):
            setattr(section, side + "_margin", Pt(op[side]))
        return
    if kind == "pageBreak":
        doc.add_page_break()
        return
    if kind == "appendList":
        style = "List Bullet" if op["style"] == "bullet" else "List Number"
        if style not in doc.styles:
            raise DocumentError("The document lacks the selected list style.")
        for item in op["items"]:
            doc.add_paragraph(item, style)
        return
    if kind == "insertImage":
        from PIL import Image
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        anchor = select(doc, op["after"])[0] if "after" in op else None
        if anchor is not None and anchor._p.xpath("./w:pPr/w:sectPr"):
            raise DocumentError("Choose an anchor outside a section break.")
        try:
            data = base64.b64decode(op["png"], validate=True)
            with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
                w, h = image.size
                if max(w, h) > 4096 or image.is_animated:
                    raise DocumentError("Use a static PNG up to 4096 pixels per side.")
                image.verify()
        except (ValueError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
            raise DocumentError("Invalid PNG.") from exc
        if op["width"] * h / w > 1584:
            raise DocumentError(
                "Reduce the width to keep the image height within 1584 points."
            )
        paragraph = doc.add_paragraph()
        if anchor is not None:
            anchor._p.addnext(paragraph._p)
        paragraph.alignment = WD_ALIGN_PARAGRAPH[op.get("align", "center").upper()]
        picture = paragraph.add_run().add_picture(
            io.BytesIO(data), width=Pt(op["width"]), height=Pt(op["width"] * h / w)
        )
        picture._inline.docPr.set("descr", op["alt"])
        if "caption" in op:
            paragraph.paragraph_format.keep_with_next = True
            caption = doc.add_paragraph(
                op["caption"], "Caption" if "Caption" in doc.styles else None
            )
            caption.alignment = paragraph.alignment
            paragraph._p.addnext(caption._p)
        return
    if kind == "insertTable":
        rows = op["rows"]
        if any(len(row) != len(rows[0]) for row in rows):
            raise DocumentError("Use a rectangular table.")
        table = doc.add_table(rows=len(rows), cols=len(rows[0]))
        if "Table Grid" in doc.styles:
            table.style = "Table Grid"
        for row, values in zip(table.rows, rows):
            for cell, value in zip(row.cells, values):
                cell.text = value
        return
    if kind in ("setCell", "setTableHeader", "shadeCell"):
        from docx.oxml import OxmlElement

        table = doc.tables[op["table"] - 1]
        if table._tbl.xpath(
            ".//w:gridSpan|.//w:vMerge|.//w:hMerge|.//w:gridBefore|.//w:gridAfter"
        ):
            raise DocumentError("Merged and irregular tables are protected.")
        if kind == "setTableHeader":
            props = table.rows[0]._tr.get_or_add_trPr()
            header = props.find(qn("w:tblHeader"))
            if header is None:
                header = OxmlElement("w:tblHeader")
                props.append(header)
            header.set(qn("w:val"), "1" if op["enabled"] else "0")
            return
        cell = table.rows[op["row"] - 1].cells[op["column"] - 1]
        if kind == "shadeCell":
            props = cell._tc.get_or_add_tcPr()
            previous = props.find(qn("w:shd"))
            if previous is not None:
                props.remove(previous)
            shade = OxmlElement("w:shd")
            shade.set(qn("w:val"), "clear")
            shade.set(qn("w:fill"), op["color"][1:])
            props.insert_element_before(
                shade, "w:noWrap", "w:tcMar", "w:textDirection", "w:vAlign"
            )
            return
        if cell.tables or len(cell.paragraphs) != 1 or not plain(cell.paragraphs[0]):
            raise DocumentError("The target cell is protected.")
        cell.paragraphs[0].text = op["text"]
        return
    if kind in ("header", "footer"):
        index = op["section"] - 1
        section = doc.sections[index]
        part = getattr(section, kind)
        if (
            (index and part.is_linked_to_previous)
            or (
                index + 1 < len(doc.sections)
                and getattr(doc.sections[index + 1], kind).is_linked_to_previous
            )
            or part.tables
            or len(part.paragraphs) != 1
            or not plain(part.paragraphs[0])
        ):
            raise DocumentError("Linked or complex headers and footers are protected.")
        part.paragraphs[0].text = op["text"]
        return
    if kind == "append":
        paragraph = doc.add_paragraph(op["text"])
    else:
        paragraph, runs = select(doc, op["target"])
    if kind in ("append", "style"):
        if "level" in op:
            paragraph.style = "Heading " + str(op["level"]) if op["level"] else "Normal"
    elif kind == "insertParagraph":
        new = paragraph.insert_paragraph_before(op["text"])
        if op["position"] == "after":
            if paragraph._p.xpath("./w:pPr/w:sectPr"):
                raise DocumentError("Cannot insert across a section boundary.")
            paragraph._p.addnext(new._p)
    elif kind == "formatParagraph":
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        if "lineSpacingPercent" in op:
            paragraph.paragraph_format.line_spacing = op["lineSpacingPercent"] / 100
        if "align" in op:
            paragraph.alignment = WD_ALIGN_PARAGRAPH[op["align"].upper()]
        for key, attr in (
            ("spaceBefore", "space_before"),
            ("spaceAfter", "space_after"),
            ("rightIndent", "right_indent"),
            ("leftIndent", "left_indent"),
            ("firstLineIndent", "first_line_indent"),
        ):
            if key in op:
                setattr(paragraph.paragraph_format, attr, Pt(op[key]))
    elif kind == "setPagination":
        for key, attr in (
            ("widowControl", "widow_control"),
            ("pageBreakBefore", "page_break_before"),
            ("keepTogether", "keep_together"),
            ("keepWithNext", "keep_with_next"),
        ):
            if key in op:
                setattr(paragraph.paragraph_format, attr, op[key])
    elif kind == "highlightText":
        from docx.enum.text import WD_COLOR_INDEX

        color = {
            "yellow": WD_COLOR_INDEX.YELLOW,
            "green": WD_COLOR_INDEX.BRIGHT_GREEN,
            "cyan": WD_COLOR_INDEX.TURQUOISE,
            "pink": WD_COLOR_INDEX.PINK,
            "none": None,
        }[op["color"]]
        for run in runs:
            run.font.highlight_color = color
    elif kind == "replace":
        runs[0].text = op["text"]
        for run in runs[1:]:
            run._r.getparent().remove(run._r)
    elif kind == "comment":
        doc.add_comment(runs, text=op["text"], author="Ash", initials="A")
    elif kind == "format":
        for run in runs:
            for key in ("bold", "italic", "underline"):
                if key in op:
                    setattr(run, key, op[key])
            if "font" in op:
                run.font.name = op["font"]
                run._r.rPr.rFonts.set(qn("w:eastAsia"), op["font"])
            if "size" in op:
                run.font.size = Pt(op["size"])
            if "color" in op:
                run.font.color.rgb = RGBColor.from_string(op["color"][1:])


def render_document(source, edits):
    if type(edits) is not list or not 1 <= len(edits) <= 100:
        raise DocumentError("Use 1–100 document operations.")
    for edit in edits:
        validate_edit(edit)
    try:
        import docx
    except ImportError as exc:
        raise DocumentError("Writing requires a host with python-docx 1.2.0.") from exc
    try:
        original = check_package(source) if source else set()
        doc = docx.Document(io.BytesIO(source) if source else None)
        if doc.settings.element.xpath(
            ".//w:documentProtection|.//w:trackRevisions"
        ) or doc.element.xpath(
            ".//w:ins|.//w:del|.//w:moveFrom|.//w:moveTo|.//w:rPrChange|.//w:pPrChange"
        ):
            raise DocumentError("Use Word to review protected or tracked documents.")
        for edit in edits:
            apply(doc, edit)
        output = io.BytesIO()
        doc.save(output)
        data = output.getvalue()
        if original - check_package(data):
            raise DocumentError("The copy would lose original package parts.")
        docx.Document(io.BytesIO(data))
        return data
    except DocumentError:
        raise
    except Exception as exc:
        raise DocumentError(
            "Cannot edit this DOCX. Check the source, indexes and document styles."
        ) from exc
