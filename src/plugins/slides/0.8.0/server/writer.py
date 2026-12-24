"""Create and revise ordinary PPTX files in memory. No desktop automation."""

import base64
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
COLOR = STYLE["color"]
STYLE["align"] = {"type": "string", "enum": ["left", "center", "right"]}
FRAME = {"left": ORIGIN, "top": ORIGIN, "width": SIZE, "height": SIZE}
PLACEMENT = {"slide": SLIDE, **FRAME}
ROW = {"type": "integer", "minimum": 1, "maximum": 30}
COLUMN = {**ROW, "maximum": 12}
CELL = {**LINE, "minLength": 0, "maxLength": 512, "pattern": r"^[^\r\n]*$"}
LABEL = {**LINE, "maxLength": 128}
SHAPES = {
    "type": "string",
    "enum": ["rectangle", "roundedRectangle", "ellipse", "triangle", "rightArrow"],
}


def array(items, limit):
    return {"type": "array", "minItems": 1, "maxItems": limit, "items": items}


SERIES = {
    "type": "object",
    "additionalProperties": False,
    "required": ["label", "values"],
    "properties": {
        "label": LABEL,
        "values": array({"type": "number", "minimum": -1e15, "maximum": 1e15}, 100),
    },
}
# The file tool schema and runtime checks use the same required and optional fields.
OPERATIONS = {
    "alignShapes": (
        {
            "slide": SLIDE,
            "shapeIds": array(SELECTION["shapeId"], 100),
            "edge": {
                "type": "string",
                "enum": ["left", "center", "right", "top", "middle", "bottom"],
            },
        },
        {},
    ),
    "distributeShapes": (
        {
            "slide": SLIDE,
            "shapeIds": array(SELECTION["shapeId"], 100),
            "axis": {"type": "string", "enum": ["horizontal", "vertical"]},
        },
        {},
    ),
    "setLayer": (
        {**SELECTION, "position": {"type": "string", "enum": ["front", "back"]}},
        {},
    ),
    "addSlide": ({"title": LINE}, {"body": TEXT}),
    "addBlankSlide": ({}, {}),
    "moveSlide": ({"slide": SLIDE, "position": SLIDE}, {}),
    "setSlideHidden": ({"slide": SLIDE, "hidden": {"type": "boolean"}}, {}),
    "setBackground": ({"slide": SLIDE, "color": COLOR}, {}),
    "addTextBox": ({**PLACEMENT, "text": TEXT}, STYLE),
    "addImage": (
        {
            **PLACEMENT,
            "png": {
                "type": "string",
                "maxLength": 122880,
                "pattern": "^iVBORw0KGgo[A-Za-z0-9+/]+={0,2}$",
                "description": "Base64 PNG, up to 90 KiB and 4096 pixels per dimension. Contain by default or use cover to crop centrally.",
            },
        },
        {"fit": {"type": "string", "enum": ["contain", "cover"]}, "alt": LABEL},
    ),
    "addShape": ({**PLACEMENT, "shape": SHAPES, "fill": COLOR}, {"line": COLOR}),
    "moveShape": ({**SELECTION, **FRAME}, {}),
    "restoreMasterBackground": ({"slide": SLIDE}, {}),
    "rotateShape": ({**SELECTION, "degrees": {**ORIGIN, "maximum": 359}}, {}),
    "setShapeFill": ({**SELECTION, "color": COLOR}, {}),
    "setShapeLine": (
        {**SELECTION, "color": COLOR, "weight": {**SIZE, "maximum": 20}},
        {},
    ),
    "setTableCellFill": (
        {**SELECTION, "row": ROW, "column": COLUMN, "color": COLOR},
        {},
    ),
    "addTable": (
        {**PLACEMENT, "rows": array(array(CELL, 12), 30)},
        {"headerFill": COLOR},
    ),
    "setTableCell": ({**SELECTION, "row": ROW, "column": COLUMN, "text": CELL}, {}),
    "setNotes": ({"slide": SLIDE, "text": TEXT}, {}),
    "addChart": (
        {
            **PLACEMENT,
            "chartType": {"type": "string", "enum": ["column", "bar", "line", "pie"]},
            "categories": array(LABEL, 100),
            "series": array(SERIES, 8),
        },
        {"title": LABEL},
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
    for name in ("create_presentation", "edit_copy"):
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
        if name == "edit_copy":
            fields.update(
                path={"type": "string"},
                expected_sha256={"type": "string", "pattern": "^[0-9a-f]{64}$"},
            )
        tools.append(
            {
                "name": name,
                "description": (
                    (
                        "Create a new 16:9 PPTX. Begin with addSlide or addBlankSlide. "
                        if name == "create_presentation"
                        else "Edit a separate PPTX copy using the sha256 from read_file. "
                    )
                    + "Never overwrite. Apply operations in sequence. Use 1-based slide numbers, "
                    "shapeId from read_file and coordinates in points. Tables use rectangular rows. "
                    "Charts use one value per category per series. setNotes replaces speaker notes. Review layout_warnings and check_file_layout before delivery."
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
    if "enum" in rule:
        return value in rule["enum"]
    if rule["type"] == "object":
        fields = rule["properties"]
        return (
            isinstance(value, dict)
            and value.keys() == fields.keys()
            and all(valid_value(value[k], fields[k]) for k in fields)
        )
    if rule["type"] == "array":
        return (
            isinstance(value, list)
            and rule["minItems"] <= len(value) <= rule["maxItems"]
            and all(valid_value(item, rule["items"]) for item in value)
        )
    if rule["type"] == "number":
        return (
            type(value) in (float, int) and rule["minimum"] <= value <= rule["maximum"]
        )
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
    if edit["type"] == "addTable" and len({len(row) for row in edit["rows"]}) != 1:
        raise DeckError("Provide the same number of cells in each row.")
    if edit["type"] == "addChart":
        series, categories = edit["series"], edit["categories"]
        if any(len(item["values"]) != len(categories) for item in series):
            raise DeckError("Supply one number per category in each series.")
        if edit["chartType"] == "pie" and (
            len(series) != 1
            or min(series[0]["values"]) < 0
            or max(series[0]["values"]) <= 0
        ):
            raise DeckError(
                "Use one nonnegative series with a positive total for a pie."
            )
        # The embedded Excel workbook treats leading equals and URLs specially.
        for label in categories + [item["label"] for item in series]:
            if label.startswith(("=", "{=")) or re.match(
                r"(?i)(?:\w+://|mailto:|external:|internal:)", label
            ):
                raise DeckError("Use plain chart labels without formulas or links.")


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


def add_box(slide, text, left, top, width, height, size, style=None):
    from pptx.enum.text import MSO_AUTO_SIZE
    from pptx.util import Pt

    box = slide.shapes.add_textbox(Pt(left), Pt(top), Pt(width), Pt(height))
    frame = box.text_frame
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.word_wrap = True
    frame.text = text
    style_text(frame, {"size": size, **(style or {})})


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


def style_text(frame, op):
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Pt

    for paragraph in frame.paragraphs:
        if "align" in op:
            paragraph.alignment = PP_ALIGN[op["align"].upper()]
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


def solid(fill, color):
    from pptx.dml.color import RGBColor

    fill.solid()
    fill.fore_color.rgb = RGBColor.from_string(color[1:])


def add_chart(slide, bounds, op):
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION

    kinds = {
        "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
        "bar": XL_CHART_TYPE.BAR_CLUSTERED,
        "line": XL_CHART_TYPE.LINE,
        "pie": XL_CHART_TYPE.PIE,
    }
    data = CategoryChartData()
    data.categories = op["categories"]
    for item in op["series"]:
        data.add_series(item["label"], item["values"])
    chart = slide.shapes.add_chart(kinds[op["chartType"]], *bounds, data).chart
    if "title" in op:
        chart.has_title = True
        chart.chart_title.text_frame.text = op["title"]
    chart.has_legend = len(op["series"]) > 1 or op["chartType"] == "pie"
    if chart.has_legend:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False


def arrange(slide, op):
    ids = op["shapeIds"]
    distribute = op["type"] == "distributeShapes"
    if len(ids) < (3 if distribute else 2) or len(set(ids)) != len(ids):
        raise DeckError(
            "Select at least two distinct shapes for alignment or three for distribution."
        )
    shapes = [shape for shape in slide.shapes if shape.shape_id in ids]
    if {shape.shape_id for shape in shapes} != set(ids) or len(shapes) != len(ids):
        raise DeckError("Choose unique top-level shape IDs on this slide.")
    if any(s.rotation or s.is_placeholder for s in shapes):
        raise DeckError("Arrange unrotated, non-placeholder objects.")
    edge = op.get("edge")
    horizontal = op.get("axis") == "horizontal" or edge in ("left", "center", "right")
    pos, size = ("left", "width") if horizontal else ("top", "height")
    shapes.sort(key=lambda s: getattr(s, pos))
    start = getattr(shapes[0], pos)
    end = max(getattr(s, pos) + getattr(s, size) for s in shapes)
    if distribute:
        gap = (end - start - sum(getattr(s, size) for s in shapes)) / (len(shapes) - 1)
        if gap < 0:
            raise DeckError("Increase the span before distributing these shapes.")
        for shape in shapes:
            setattr(shape, pos, round(start))
            start += getattr(shape, size) + gap
    else:
        fraction = (
            0 if edge in ("left", "top") else 1 if edge in ("right", "bottom") else 0.5
        )
        for shape in shapes:
            setattr(
                shape,
                pos,
                round(start + fraction * (end - start - getattr(shape, size))),
            )


def apply(deck, op):
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Pt

    kind = op["type"]
    width, height = deck.slide_width.pt, deck.slide_height.pt
    if kind in ("addSlide", "addBlankSlide"):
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
        if kind == "addBlankSlide":
            return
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
    if kind == "moveSlide":
        if op["position"] > len(deck.slides):
            raise DeckError("Choose an existing slide position.")
        # Reorder references only. Keep the slide part and its relationships intact.
        order = deck.slides._sldIdLst
        ref = order[op["slide"] - 1]
        order.remove(ref)
        order.insert(op["position"] - 1, ref)
        return
    if kind in ("alignShapes", "distributeShapes"):
        arrange(slide, op)
        return
    if kind == "setSlideHidden":
        slide._element.set("show", "0" if op["hidden"] else "1")
        return
    if kind == "restoreMasterBackground":
        # python-pptx exposes inheritance as a read-only property.
        slide._element.cSld._remove_bg()
        return
    if kind == "setBackground":
        solid(slide.background.fill, op["color"])
        return
    if kind == "setNotes":
        notes = slide.notes_slide.notes_text_frame
        if notes is None:
            raise DeckError("The slide has no notes placeholder.")
        notes.text = op["text"]
        return
    if "left" in op:
        if op["left"] + op["width"] > width or op["top"] + op["height"] > height:
            raise DeckError("Keep the object within the slide.")
        bounds = tuple(Pt(op[k]) for k in FRAME)
    if kind == "addTextBox":
        add_box(
            slide, op["text"], op["left"], op["top"], op["width"], op["height"], 18, op
        )
        return
    if kind == "addImage":
        from PIL import Image

        try:
            blob = base64.b64decode(op["png"], validate=True)
            with Image.open(io.BytesIO(blob), formats=["PNG"]) as image:
                w, h = image.size
                if max(w, h) > 4096:
                    raise DeckError("Use a PNG no larger than 4096 pixels per side.")
                image.verify()
        except (ValueError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
            raise DeckError("Invalid PNG image.") from exc
        left, top, width, height = bounds
        if op.get("fit") == "cover":
            picture = slide.shapes.add_picture(
                io.BytesIO(blob), left, top, width, height
            )
            ratio = (w / h) / (width / height)
            if ratio > 1:
                picture.crop_left = picture.crop_right = (1 - 1 / ratio) / 2
            else:
                picture.crop_top = picture.crop_bottom = (1 - ratio) / 2
        else:
            scale = min(width / w, height / h)
            w, h = round(w * scale), round(h * scale)
            picture = slide.shapes.add_picture(
                io.BytesIO(blob), left + (width - w) // 2, top + (height - h) // 2, w, h
            )
        if "alt" in op:
            picture._element.nvPicPr.cNvPr.set("descr", op["alt"])
        return
    if kind == "addShape":
        shapes = {
            "rectangle": MSO_SHAPE.RECTANGLE,
            "roundedRectangle": MSO_SHAPE.ROUNDED_RECTANGLE,
            "ellipse": MSO_SHAPE.OVAL,
            "triangle": MSO_SHAPE.ISOSCELES_TRIANGLE,
            "rightArrow": MSO_SHAPE.RIGHT_ARROW,
        }
        shape = slide.shapes.add_shape(shapes[op["shape"]], *bounds)
        solid(shape.fill, op["fill"])
        if "line" in op:
            solid(shape.line.fill, op["line"])
        else:
            shape.line.fill.background()
        return
    if kind == "addChart":
        add_chart(slide, bounds, op)
        return
    if kind == "addTable":
        rows = op["rows"]
        table = slide.shapes.add_table(len(rows), len(rows[0]), *bounds).table
        for i, row in enumerate(rows):
            for j, text in enumerate(row):
                cell = table.cell(i, j)
                cell.text = text
                if i == 0 and "headerFill" in op:
                    solid(cell.fill, op["headerFill"])
        return
    shapes = [s for s in slide.shapes if s.shape_id == op["shapeId"]]
    if len(shapes) != 1:
        raise DeckError("Choose a unique top-level shape ID.")
    shape = shapes[0]
    if kind == "setLayer":
        tree = slide.shapes._spTree
        tree.remove(shape._element)
        if op["position"] == "front":
            tree.insert_element_before(shape._element, "p:extLst")
        else:
            tree.insert(2, shape._element)
        return
    if kind == "moveShape":
        if shape.has_table:
            raise DeckError("Table geometry is determined by row and column sizes.")
        shape.left, shape.top, shape.width, shape.height = bounds
        return
    if kind in ("rotateShape", "setShapeFill", "setShapeLine"):
        from pptx.enum.shapes import MSO_SHAPE_TYPE

        if shape.shape_type not in (
            MSO_SHAPE_TYPE.AUTO_SHAPE,
            MSO_SHAPE_TYPE.TEXT_BOX,
        ) and not (
            kind == "rotateShape" and shape.shape_type == MSO_SHAPE_TYPE.PICTURE
        ):
            raise DeckError(
                "Choose a text box or AutoShape, or a picture for rotation."
            )
        if kind == "rotateShape":
            shape.rotation = op["degrees"]
        elif kind == "setShapeFill":
            solid(shape.fill, op["color"])
        else:
            solid(shape.line.fill, op["color"])
            shape.line.width = Pt(op["weight"])
        return
    if kind in ("setTableCell", "setTableCellFill"):
        if not shape.has_table:
            raise DeckError("Select a table.")
        cell = shape.table.cell(op["row"] - 1, op["column"] - 1)
        if cell.is_spanned or cell.is_merge_origin:
            raise DeckError("Select an unmerged cell.")
        if kind == "setTableCellFill":
            solid(cell.fill, op["color"])
        else:
            cell.text = op["text"]
        return
    if not shape.has_text_frame or not shape.text:
        raise DeckError("Select a nonempty top-level text shape by ID.")
    frame = shape.text_frame
    if kind == "replaceText":
        replace(frame, op["target"], op["text"])
        return
    if frame._txBody.xpath(".//a:fld"):
        raise DeckError("Fields are protected.")
    style_text(frame, op)


def render_deck(source, edits):
    if type(edits) is not list or not 1 <= len(edits) <= 100:
        raise DeckError("Use 1–100 slide operations.")
    for edit in edits:
        validate_edit(edit)
    try:
        from pptx import Presentation
        from pptx.util import Pt
    except ImportError as exc:
        raise DeckError(
            "The PowerPoint writer could not load python-pptx. Reinstall the plugin."
        ) from exc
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
