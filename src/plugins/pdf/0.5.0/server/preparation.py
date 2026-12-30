"""Common preflight and independent read-back for the sharing tools."""

import io
from math import isclose, isfinite

from PIL import Image
from pypdf.generic import IndirectObject

from native import Snapshot, check
from structure import Invalid, reader, restrictions


def prepare(name, source, args, output):
    from compression import compress
    from crop import crop
    from privacy import sanitize
    from redaction import redact

    data, sha = source
    doc = reader(data)
    if restrictions(doc):
        raise Invalid(
            "Signed, protected and interactive PDFs cannot be rewritten by this tool."
        )
    # PDFium checks signatures independently of the AcroForm inventory.
    with Snapshot(data, sha) as snapshot:
        first = snapshot.page(1)
        if first.get("annotationRestriction") or first["pageCount"] != len(doc.pages):
            raise Invalid(
                "The document is restricted or its page count is inconsistent."
            )
        fn = {
            "compress": compress,
            "crop": crop,
            "sanitize": sanitize,
            "redact": redact,
        }[name]
        report = fn(doc, snapshot, args, output)
    check()
    return len(doc.pages), report


def bounds(rect):
    x, y, w, h = (rect[k] for k in ("x", "y", "width", "height"))
    # The reader transmits f32 coordinates. Accept only their rounding error.
    if not (
        0 <= x < 1 and 0 <= y < 1 and x < x + w <= 1.0000001 and y < y + h <= 1.0000001
    ):
        raise Invalid("Keep every nonempty rectangle inside the displayed page.")
    return x, y, min(1, x + w), min(1, y + h)


def rgb(raster):
    with Image.open(io.BytesIO(raster["png"])) as image:
        if image.size != (raster["width"], raster["height"]):
            raise Invalid("Unexpected dimensions for the rendered page.")
        return image.convert("RGB")


def page_unit(page):
    """Physical points per PDF coordinate. PDFium reports the unscaled viewport."""
    value = page["/UserUnit"] if "/UserUnit" in page else 1
    if not isinstance(value, (int, float)) or not isfinite(value) or value <= 0:
        raise Invalid("The PDF page has an invalid scale.")
    return float(value)


def require_size(raster, w, h):
    if not (
        isclose(w, raster["widthPoints"], abs_tol=0.01, rel_tol=1e-5)
        and isclose(h, raster["heightPoints"], abs_tol=0.01, rel_tol=1e-5)
    ):
        raise Invalid("Page dimensions disagree between the PDF readers.")


def objects(document):
    """Walk live indirect and inline dictionaries, including shared resources, once."""
    stack = [document.root_object]
    if document.metadata is not None:
        stack.append(document.metadata)
    # Keep wrappers alive while pypdf lazily materializes indirect objects.
    # Otherwise Python can reuse an id and skip an unrelated dictionary.
    visited = {}
    while stack:
        item = stack.pop()
        if isinstance(item, IndirectObject):
            item = item.get_object()
        if not isinstance(item, (dict, list)) or id(item) in visited:
            continue
        if len(visited) >= 250000:
            raise Invalid("The document contains too many objects to verify.")
        if not len(visited) % 256:
            check()
        visited[id(item)] = item
        yield item
        stack.extend(item.values() if isinstance(item, dict) else item)


def remove_unused(writer):
    # The pinned writer's public deduplication routine also decodes and caches
    # every stream, even with deduplication disabled. Use just its reachability
    # pass so that an image-only document never expands in memory as a whole.
    live = writer._find_reachable_objects()
    for index in range(len(writer._objects)):
        if index + 1 not in live:
            writer._objects[index] = None


def verify_rewrite(saved):
    """Writer output must be a fresh PDF with no old revision or orphan objects."""
    if "/Prev" in saved.trailer or saved.xref_objStm:
        raise Invalid("An unexpected previous revision or object stream remains.")
    # PdfWriter emits a conventional cross-reference table for a fresh document.
    # A scalar or stream may also have an indirect object number.
    reachable = set()
    stack = list(saved.trailer.values())
    while stack:
        obj = stack.pop()
        if isinstance(obj, IndirectObject):
            if obj.idnum in reachable:
                continue
            reachable.add(obj.idnum)
            obj = obj.get_object()
        if isinstance(obj, dict):
            stack.extend(obj.values())
        elif isinstance(obj, list):
            stack.extend(obj)
    live = {
        n
        for table in saved.xref.values()
        for n, offset in table.items()
        if n and offset and not saved.xref_free_entry.get(0, {}).get(n)
    }
    if live - reachable:
        raise Invalid("Unreferenced objects remain in the saved PDF.")
