"""Create and revise ordinary PPTX files in memory. No desktop automation."""

import io
import re
from importlib.util import find_spec
from zipfile import ZipFile


class DeckError(Exception):
    pass


SLIDE = {"type": "integer", "minimum": 1, "maximum": 4096}
SELECTION = {
    "slide": SLIDE,
    "shapeId": {"type": "integer", "minimum": 1, "maximum": 2147483647},
}
ORIGIN = {"type": "integer", "minimum": 0, "maximum": 4032}
SIZE = {**ORIGIN, "minimum": 1}
TEXT = {"type": "string", "minLength": 1, "maxLength": 8192}
LINE = {**TEXT, "maxLength": 4096, "pattern": r"^[^\r\n]+$"}
STYLE = {
    "bold": {"type": "boolean"},
    "italic": {"type": "boolean"},
    "font": {**LINE, "maxLength": 64},
    "size": {"type": "integer", "minimum": 1, "maximum": 400},
    "color": {"type": "string", "pattern": "^#[a-fA-F0-9]{6}$"},
}
# The file tool schema and runtime checks use the same required and optional fields.
OPERATIONS = {
    "addSlide": ({"title": LINE}, {"body": TEXT}),
    "addTextBox": (
        {
            "slide": SLIDE,
            "text": TEXT,
            "left": ORIGIN,
            "top": ORIGIN,
            "width": SIZE,
            "height": SIZE,
        },
        {},
    ),
    "replaceText": ({**SELECTION, "target": LINE, "text": LINE}, {}),
    "format": (SELECTION, STYLE),
}


def file_tools():
    if find_spec("pptx") is None:
        return []
    variants = [
        {
            "type": "object",
            "additionalProperties": False,
            "properties": {"type": {"const": name}, **required, **optional},
            "required": ["type", *required],
        }
        for name, (required, optional) in OPERATIONS.items()
    ]
    tools = []
    for name in ("slides_create", "slides_edit_copy"):
        fields = {
            "output": {
                "type": "string",
                "description": "New absolute local .pptx path.",
            },
            "operations": {
                "type": "array",
                "minItems": 1,
                "maxItems": 100,
                "items": {"oneOf": variants},
            },
        }
        if name == "slides_edit_copy":
            fields.update(
                path={"type": "string"},
                expected_sha256={"type": "string", "pattern": "^[0-9a-f]{64}$"},
            )
        tools.append(
            {
                "name": name,
                "description": (
                    (
                        "Create a new 16:9 PPTX. Begin with addSlide. "
                        if name == "slides_create"
                        else "Edit a separate PPTX copy using the sha256 from slides_read. "
                    )
                    + "Never overwrite. Apply operations in sequence. Use 1-based slide numbers, "
                    "shapeId from slides_read and coordinates in points. Replace a unique phrase "
                    "or format all text in one shape."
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


def valid_value(value, rule):
    if rule["type"] == "string":
        return (
            type(value) is str
            and rule.get("minLength", 1) <= len(value) <= rule.get("maxLength", 8192)
            and not re.search(r"[\x00-\x09\x0b-\x1f\ud800-\udfff]", value)
            and ("pattern" not in rule or re.fullmatch(rule["pattern"], value))
        )
    if rule["type"] == "boolean":
        return type(value) is bool
    return type(value) is int and rule["minimum"] <= value <= rule["maximum"]


def validate_edit(edit):
    if (
        not isinstance(edit, dict)
        or not isinstance(edit.get("type"), str)
        or edit["type"] not in OPERATIONS
    ):
        raise DeckError("Unsupported PPTX operation.")
    required, optional = OPERATIONS[edit["type"]]
    rules = required | optional
    if (
        not required.keys() <= edit.keys()
        or edit.keys() - rules.keys() - {"type"}
        or (edit["type"] == "format" and not optional.keys() & edit.keys())
        or not all(
            valid_value(edit[key], rules[key]) for key in rules.keys() & edit.keys()
        )
    ):
        raise DeckError("Check PPTX operation fields and value types.")


def check_parts(data):
    # The entry point has checked the input archive's size and slide relationships.
    with ZipFile(io.BytesIO(data)) as archive:
        for name in archive.namelist():
            lower = name.lower()
            if "_xmlsignatures/" in lower or "vbaproject" in lower:
                raise DeckError(
                    "Signed or macro-enabled presentations are not editable."
                )
            if lower.endswith((".xml", ".rels")):
                xml = archive.read(name)
                if b"\0" in xml or b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
                    raise DeckError("Unsupported PPTX XML.")
                if lower == "ppt/presentation.xml" and (
                    b"modifyVerifier" in xml or b"readOnlyRecommended" in xml
                ):
                    raise DeckError("Use PowerPoint to review protected presentations.")
        return set(archive.namelist())


def add_box(slide, text, left, top, width, height, size):
    from pptx.enum.text import MSO_AUTO_SIZE
    from pptx.util import Pt

    box = slide.shapes.add_textbox(Pt(left), Pt(top), Pt(width), Pt(height))
    frame = box.text_frame
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.word_wrap = True
    frame.text = text
    for paragraph in frame.paragraphs:
        for run in paragraph.runs:
            run.font.size = Pt(size)


def replace(frame, target, text):
    # Retain runs outside the target and inherit the first matched run's style.
    matches = [p for p in frame.paragraphs if target in p.text]
    if len(matches) != 1 or matches[0].text.find(target) != matches[0].text.rfind(
        target
    ):
        raise DeckError("Select a unique phrase within one paragraph of the shape.")
    paragraph = matches[0]
    if paragraph._p.xpath(".//a:br|.//a:fld|.//a:hlinkClick|.//a:hlinkMouseOver"):
        raise DeckError("Select plain text without line breaks, fields or hyperlinks.")
    start = paragraph.text.index(target)
    end = start + len(target)
    pos = 0
    for run in paragraph.runs:
        original = run.text
        left, right = max(0, start - pos), min(len(original), end - pos)
        pos += len(original)
        if left < right:
            run.text = original[:left] + text + original[right:]
            text = ""


def apply(deck, op):
    from pptx.dml.color import RGBColor
    from pptx.util import Pt

    kind = op["type"]
    width, height = deck.slide_width.pt, deck.slide_height.pt
    if kind == "addSlide":
        blank = next(
            (
                layout
                for layout in deck.slide_layouts
                if layout._element.get("type") == "blank"
            ),
            None,
        )
        if blank is None:
            raise DeckError("A blank layout is required to append slides.")
        slide = deck.slides.add_slide(blank)
        add_box(
            slide,
            op["title"],
            width * 0.06,
            height * 0.06,
            width * 0.88,
            height * 0.18,
            32,
        )
        if "body" in op:
            add_box(
                slide,
                op["body"],
                width * 0.06,
                height * 0.27,
                width * 0.88,
                height * 0.66,
                20,
            )
        return
    slide = deck.slides[op["slide"] - 1]
    if kind == "addTextBox":
        if op["left"] + op["width"] > width or op["top"] + op["height"] > height:
            raise DeckError("Keep the text box within the slide.")
        add_box(slide, op["text"], op["left"], op["top"], op["width"], op["height"], 18)
        return
    shapes = [s for s in slide.shapes if s.shape_id == op["shapeId"]]
    if len(shapes) != 1 or not shapes[0].has_text_frame or not shapes[0].text:
        raise DeckError("Select a nonempty top-level text shape by ID.")
    frame = shapes[0].text_frame
    if kind == "replaceText":
        replace(frame, op["target"], op["text"])
        return
    if frame._txBody.xpath(".//a:fld"):
        raise DeckError("Fields are protected.")
    for paragraph in frame.paragraphs:
        for run in paragraph.runs:
            font = run.font
            if "font" in op:
                font.name = op["font"]
            if "size" in op:
                font.size = Pt(op["size"])
            if "bold" in op:
                font.bold = op["bold"]
            if "italic" in op:
                font.italic = op["italic"]
            if "color" in op:
                font.color.rgb = RGBColor.from_string(op["color"][1:])


def render_deck(source, edits):
    if type(edits) is not list or not 1 <= len(edits) <= 100:
        raise DeckError("Use 1–100 slide operations.")
    for edit in edits:
        validate_edit(edit)
    try:
        from pptx import Presentation
        from pptx.util import Pt
    except ImportError as exc:
        raise DeckError("The Slides writer could not load python-pptx. Reinstall the plugin.") from exc
    try:
        original = check_parts(source) if source else set()
        deck = Presentation(io.BytesIO(source) if source else None)
        if not source:
            deck.slide_width, deck.slide_height = Pt(960), Pt(540)
        for edit in edits:
            apply(deck, edit)
        output = io.BytesIO()
        deck.save(output)
        data = output.getvalue()
        if original - check_parts(data):
            raise DeckError("The copy would lose original package parts.")
        reopened = Presentation(io.BytesIO(data))
        if len(reopened.slides) != len(deck.slides):
            raise DeckError("The saved slide count changed.")
        return data
    except DeckError:
        raise
    except Exception as exc:
        raise DeckError(
            "Cannot edit this PPTX. Check slide numbers, shape IDs and layout."
        ) from exc
