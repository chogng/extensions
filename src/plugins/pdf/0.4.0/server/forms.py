"""Read and fill existing AcroForm widgets. No flattening or script execution."""

from collections import Counter
from dataclasses import dataclass
import io
import json
import re

from pypdf.generic import (
    ArrayObject,
    BooleanObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NullObject,
    NumberObject,
    TextStringObject,
)
from pypdf import PdfWriter, PdfReader

from geometry import displayed_bounds
from native import check, citation
from structure import ExportPlan, Invalid, metadata, reader, xmp


@dataclass
class Field:
    item: dict
    widgets: list
    info: dict
    alignment: int


def _states(widget):
    if "/AP" not in widget or "/N" not in widget["/AP"]:
        return []
    normal = widget["/AP"]["/N"]
    if not isinstance(normal, dict) or hasattr(normal, "get_data"):
        return []
    return [str(k) for k in normal]


def _info(name, values, widgets, pages):
    flags = int(values.get("/Ff", 0))
    ft = values.get("/FT")
    kind = {"/Tx": "text", "/Ch": "choice", "/Sig": "signature"}.get(ft, "unsupported")
    if ft == "/Btn":
        kind = "button" if flags & 65536 else "radio" if flags & 32768 else "checkbox"
    reason = None
    options = []
    if kind in ("signature", "button", "unsupported"):
        reason = kind
    elif flags & 1:
        reason = "read_only"
    elif kind == "text" and flags & (8192 | 1048576 | 16777216 | 33554432):
        reason = "special_text"
    elif kind == "choice" and flags & 2097152:
        reason = "multiple_choice"
    if not name or len(name) > 512:
        reason = "invalid_name"
    value = values.get("/V")
    if isinstance(value, NullObject):
        value = None
    if value is None and kind in ("radio", "checkbox"):
        value = next(
            (str(w["/AS"]) for w in widgets if w.get("/AS", "/Off") != "/Off"), "/Off"
        )
    if kind == "choice":
        if isinstance(value, list):
            if len(value) > 1:
                reason = reason or "multiple_choice"
            value = value[0] if value else None
        for entry in values.get("/Opt", []):
            entry = entry.get_object()
            key, label = (
                (entry[0], entry[1])
                if isinstance(entry, list) and len(entry) > 1
                else (entry, entry)
            )
            options.append(dict(value=str(key), label=str(label)))
        if len({opt["value"] for opt in options}) != len(options):
            reason = reason or "ambiguous_choice"
    if kind in ("checkbox", "radio"):
        states = [_states(w) for w in widgets]
        if any("/Off" not in group or len(group) < 2 for group in states):
            reason = reason or "missing_appearance"
        if kind == "radio" and not flags & 33554432:
            # Without RadiosInUnison, a repeated state name cannot identify a widget.
            on = [key for group in states for key in group if key != "/Off"]
            if len(set(on)) != len(on):
                reason = reason or "ambiguous_choice"
        for key in dict.fromkeys(key for group in states for key in group):
            if key != "/Off" or kind == "checkbox" or not flags & 16384:
                options.append(dict(value=key, label=key.lstrip("/")))
    if kind in ("checkbox", "radio", "choice") and not options:
        reason = reason or "missing_choices"
    if len(options) > 256 or any(
        len(opt["value"]) > 512 or len(opt["label"]) > 512 for opt in options
    ):
        reason = "too_many_choices"
        options = []
    if kind == "signature" or (kind == "text" and flags & 8192):
        value = ""
    if value is None:
        value = ""
    if len(str(value)) > 4096:
        reason = "value_too_long"
    locations = []
    for w in widgets:
        location = pages.get(id(w))
        if not location or "/Rect" not in w:
            reason = reason or "missing_widget"
            continue
        number, page = location
        box = displayed_bounds(page, w["/Rect"])
        if box:
            locations.append(dict(page=number, bounds=box))
        if not box or int(w.get("/F", 0)) & (1 | 2 | 32 | 64 | 128 | 512):
            reason = reason or "hidden_or_locked"
        if "/MK" in w and int(w["/MK"].get("/R", 0)) % 360:
            reason = reason or "rotated_widget"
    if not locations:
        reason = reason or "missing_widget"
    if len(locations) > 128:
        reason = reason or "too_many_widgets"
    return dict(
        name=name[:512],
        label=str(values.get("/TU") or name)[:512],
        kind=kind,
        value=str(value)[:4096],
        options=options,
        required=bool(flags & 2),
        multiline=kind == "text" and bool(flags & 4096),
        max_length=min(int(values.get("/MaxLen", 4096)) or 4096, 4096)
        if kind == "text"
        else 4096,
        locations=locations[:128],
        reason=reason,
    )


def _inventory(document):
    root = document.root_object
    if "/AcroForm" not in root:
        return [], []
    form = root["/AcroForm"]
    blocks = []
    if "/Perms" in root:
        blocks.append("permissions")
    if "/XFA" in form:
        blocks.append("xfa")
    if int(form.get("/SigFlags", 0)) & 3:
        blocks.append("signature")
    pages = {}
    for i, page in enumerate(document.pages, 1):
        for ref in page.annotations or []:
            key = id(ref.get_object())
            pages[key] = None if key in pages else (i, page)
    visited = set()
    result = []

    def visit(ref, prefix, inherited, depth):
        item = ref.get_object()
        if depth > 32 or id(item) in visited or len(visited) >= 10000:
            raise Invalid(
                "This form has a recursive, ambiguous or excessive field tree."
            )
        visited.add(id(item))
        name = ".".join(p for p in (prefix, str(item.get("/T", ""))) if p)
        values = {
            **inherited,
            **{
                k: item[k]
                for k in ("/FT", "/Ff", "/V", "/TU", "/MaxLen", "/Opt", "/Q")
                if k in item
            },
        }
        if (
            values.get("/FT") == "/Sig"
            and isinstance(values.get("/V"), dict)
            and "signature" not in blocks
        ):
            blocks.append("signature")
        children = []
        widgets = [item] if item.get("/Subtype") == "/Widget" else []
        for kid in item["/Kids"] if "/Kids" in item else []:
            child = kid.get_object()
            if child.get("/Subtype") == "/Widget" and "/T" not in child:
                widgets.append(child)
            else:
                children.append(kid)
        if widgets or not children:
            result.append(
                Field(
                    item,
                    widgets,
                    _info(name, values, widgets, pages),
                    int(values.get("/Q", 0)),
                )
            )
        for child in children:
            visit(child, name, values, depth + 1)

    for field in form["/Fields"] if "/Fields" in form else []:
        visit(field, "", {"/Q": form.get("/Q", 0)}, 0)
    names = Counter(field.info["name"] for field in result)
    for field in result:
        if names[field.info["name"]] > 1:
            field.info["reason"] = "ambiguous_name"
        if blocks and not field.info["reason"]:
            field.info["reason"] = blocks[0]
    return result, blocks


def fields(data, sha, offset):
    doc = reader(data)
    inventory, blocks = _inventory(doc)
    if offset > len(inventory):
        raise Invalid("Invalid form field offset.")
    rows = []
    budget = 160 * 1024
    for field in inventory[offset : offset + 100]:
        row = field.info
        for location in row["locations"]:
            location["citation"] = citation(sha, location["page"], location["bounds"])
        cost = len(json.dumps(row).encode())
        if cost > 160 * 1024:
            row.update(
                reason="field_too_large", options=[], locations=row["locations"][:1]
            )
            cost = len(json.dumps(row).encode())
        if cost > budget and rows:
            break
        rows.append(row)
        budget -= cost
    end = offset + len(rows)
    return dict(
        sha256=sha,
        saved_only=True,
        page_count=len(doc.pages),
        field_count=len(inventory),
        fields=rows,
        blocked_by=blocks,
        next_offset=end if end < len(inventory) else None,
    )


def _color(canvas, values, stroke=False):
    if values is None or len(values) not in (1, 3, 4):
        return False
    rgb = [max(0, min(1, float(v))) for v in values]
    if len(rgb) == 1:
        rgb *= 3
    elif len(rgb) == 4:
        rgb = [1 - min(1, v + rgb[3]) for v in rgb[:3]]
    (canvas.setStrokeColorRGB if stroke else canvas.setFillColorRGB)(*rgb)
    return True


def _appearance(writer, widget, field, value):
    """Generate a self-contained appearance even for forms without default fonts."""
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont

    x, y, X, Y = map(float, widget["/Rect"])
    width, height = abs(X - x), abs(Y - y)
    if not (1 <= width <= 14400 and 1 <= height <= 14400):
        raise Invalid("Unsupported form field dimensions.")
    dest = io.BytesIO()
    canvas = Canvas(dest, pagesize=(width, height), invariant=1)
    mk = widget["/MK"] if "/MK" in widget else {}
    if "/BG" in mk and _color(canvas, mk["/BG"]):
        canvas.rect(0, 0, width, height, fill=1, stroke=0)
    line = min(
        float(widget["/BS"].get("/W", 1)) if "/BS" in widget else 1,
        width / 4,
        height / 4,
    )
    if line > 0 and "/BC" in mk and _color(canvas, mk["/BC"], True):
        canvas.setLineWidth(line)
        canvas.rect(line / 2, line / 2, width - line, height - line, fill=0, stroke=1)
    pad = min(2 + line, width / 6, height / 6)
    canvas.setFillColorRGB(0, 0, 0)
    font = "Helvetica"
    try:
        value.encode("cp1252")
    except UnicodeEncodeError:
        if re.search(
            "[^\t\n\r -\u00ff\u2000-\u206f\u3000-\u303f\u3400-\u9fff\uff01-\uffef]",
            value,
        ):
            raise Invalid(
                "This field needs a script or glyph outside the supported form fonts."
            )
        font = "STSong-Light"
        if font not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(UnicodeCIDFont(font))
    horizontal = width - 2 * pad
    size = min(12, (height - 2 * pad) / 1.15)
    if size < 3:
        raise Invalid("The widget is too small for visible text.")
    while True:
        lines = []
        for paragraph in value.split("\n"):
            if not field.info["multiline"]:
                lines.append(paragraph)
                continue
            line_text = ""
            used = 0
            for c in paragraph:
                advance = pdfmetrics.stringWidth(c, font, size)
                if line_text and used + advance > horizontal:
                    lines.append(line_text)
                    line_text = ""
                    used = 0
                line_text += c
                used += advance
            lines.append(line_text)
        if len(lines) * 1.15 * size <= height - 2 * pad + 0.01 and all(
            pdfmetrics.stringWidth(text, font, size) <= horizontal + 0.01
            for text in lines
        ):
            break
        size -= 0.5
        if size < 3:
            raise Invalid("A value does not fit its field. Shorten it and try again.")
    canvas.setFont(font, size)
    align = field.alignment
    baseline = (
        height - pad - size
        if field.info["multiline"]
        else (height - size) / 2 + size * 0.16
    )
    for text in lines:
        if align == 1:
            canvas.drawCentredString(width / 2, baseline, text)
        elif align == 2:
            canvas.drawRightString(width - pad, baseline, text)
        else:
            canvas.drawString(pad, baseline, text)
        baseline -= size * 1.15
    canvas.showPage()
    canvas.save()
    source = PdfReader(io.BytesIO(dest.getvalue())).pages[0]
    appearance = DecodedStreamObject()
    appearance.set_data(source.get_contents().get_data())
    appearance[NameObject("/Type")] = NameObject("/XObject")
    appearance[NameObject("/Subtype")] = NameObject("/Form")
    appearance[NameObject("/BBox")] = source.mediabox.clone(writer)
    appearance[NameObject("/Resources")] = source["/Resources"].clone(writer)
    ap = DictionaryObject(widget["/AP"] if "/AP" in widget else {})
    ap[NameObject("/N")] = writer._add_object(appearance.flate_encode())
    widget[NameObject("/AP")] = ap


def _apply(writer, field, value):
    info = field.info
    kind = info["kind"]
    options = {row["value"]: row["label"] for row in info["options"]}
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    if info["required"] and (
        not value.strip() or kind in ("checkbox", "radio") and value == "/Off"
    ):
        raise Invalid("Cannot clear a required field.")
    if (
        len(value) > info["max_length"]
        or ("\n" in value and not info["multiline"])
        or "\t" in value
    ):
        raise Invalid("Check the length and line breaks of each form value.")
    if options and value not in options:
        raise Invalid(
            "Use exact export values from form_fields for buttons and choices."
        )
    if kind in ("radio", "checkbox"):
        field.item[NameObject("/V")] = NameObject(value)
        for widget in field.widgets:
            state = NameObject(value if value in _states(widget) else "/Off")
            widget[NameObject("/AS")] = state
            if widget is not field.item:
                widget.pop("/V", None)
    else:
        field.item[NameObject("/V")] = TextStringObject(value)
        if kind == "choice":
            field.item[NameObject("/I")] = ArrayObject(
                [NumberObject(list(options).index(value))]
            )
        for widget in field.widgets:
            if widget is not field.item:
                widget.pop("/V", None)
            _appearance(writer, widget, field, options.get(value, value))
    return value


def fill(data, edits, output):
    doc = reader(data)
    original, blocked = _inventory(doc)
    if blocked:
        raise Invalid("Protected, signed and XFA forms cannot be filled.")
    if not original:
        raise Invalid("The PDF has no interactive fields.")
    plan = ExportPlan.original(doc)
    writer = PdfWriter()
    writer.clone_document_from_reader(doc)
    inventory, _ = _inventory(writer)
    targets = {field.info["name"]: field for field in inventory}
    applied = {}
    skipped = []
    seen = set()
    for edit in edits:
        check()
        name = edit["name"]
        if name in seen:
            raise Invalid("Each field can be filled only once.")
        seen.add(name)
        target = targets.get(name)
        if target is None or target.info["reason"]:
            skipped.append(
                dict(name=name, reason=target.info["reason"] if target else "not_found")
            )
            continue
        applied[name] = _apply(writer, target, edit["value"])
    if not applied:
        raise Invalid("No requested fields were editable. Check form_fields.")
    form = writer.root_object["/AcroForm"]
    # Some PDFs deliberately rely on the viewer to draw existing values. Do not
    # disable that fallback when an untouched widget still needs it.
    auto = form["/NeedAppearances"] if "/NeedAppearances" in form else None
    keep_auto = (
        isinstance(auto, BooleanObject)
        and auto.value
        and any(
            "/AP" not in w or "/N" not in w["/AP"]
            for field in inventory
            if field.info["name"] not in applied
            for w in field.widgets
        )
    )
    form[NameObject("/NeedAppearances")] = BooleanObject(keep_auto)
    writer.write(output)
    saved = reader(output.getvalue())
    verification = plan.verify(saved, metadata(doc), xmp(doc))
    actual, blocked = _inventory(saved)
    if blocked or len(actual) != len(original):
        raise Invalid("The saved form has a different field tree.")
    for before, after in zip(original, actual, strict=True):
        name = before.info["name"]
        if after.info != {
            **before.info,
            "value": applied.get(name, before.info["value"]),
        }:
            raise Invalid("The saved form failed field or value verification.")
        if name in applied:
            for widget in after.widgets:
                if after.info["kind"] in ("checkbox", "radio"):
                    state = (
                        applied[name] if applied[name] in _states(widget) else "/Off"
                    )
                    if widget.get("/AS") != state:
                        raise Invalid("The saved button has an incorrect appearance.")
                elif not widget["/AP"]["/N"].get_data():
                    raise Invalid("A saved field has no visible appearance.")
    verification["checks"].extend(["field_tree", "field_values", "widget_appearances"])
    verification.update(filled_fields=list(applied), skipped_fields=skipped)
    if keep_auto:
        verification["warnings"].append(
            "Some original fields rely on the viewer to draw their values. Review the copy before sharing."
        )
    return len(saved.pages), verification
