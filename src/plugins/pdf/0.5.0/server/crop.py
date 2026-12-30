"""Apply displayed crop bounds without removing any of the underlying content."""

from math import isclose

from PIL import ImageChops
from pypdf.generic import RectangleObject

from geometry import viewport
from native import check, digest, Snapshot
from preparation import bounds, page_unit, require_size, rgb
from structure import (
    ExportPlan,
    Invalid,
    coordinates,
    clone_document,
    metadata,
    reader,
    xmp,
)


def _detect(raster, width, height, padding):
    # Count a printed mark in any color channel. Do not crop a white page.
    image = rgb(raster)
    r, g, b = image.split()
    ink = ImageChops.darker(r, ImageChops.darker(g, b)).point(
        lambda v: 255 if v < 245 else 0
    )
    box = ink.getbbox()
    if box is None:
        return None
    x, y, X, Y = box
    # Include the antialiasing edge and round outward before adding point margins.
    return (
        max(0, (x - 1) / image.width - padding / width),
        max(0, (y - 1) / image.height - padding / height),
        min(1, (X + 1) / image.width + padding / width),
        min(1, (Y + 1) / image.height + padding / height),
    )


def _rectangle(view, area, unit):
    width, height, (a, b, c, d, e, f) = view

    def point(x, y):
        u, v = width * x, height * (1 - y)
        return a * u + c * v + e, b * u + d * v + f

    x, y, X, Y = area
    w, h = width * (X - x), height * (Y - y)
    if w * unit < 1 or h * unit < 1:
        raise Invalid(
            "The visible crop must be at least one point wide and high on every selected page."
        )
    p, q = point(x, y), point(X, Y)
    return RectangleObject(
        [min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1])]
    )


def crop(doc, snapshot, args, output):
    pages = args["pages"] or list(range(1, len(doc.pages) + 1))
    if len(set(pages)) != len(pages) or max(pages) > len(doc.pages):
        raise Invalid("Choose distinct physical pages within the document.")
    if args["bounds"] is not None and args["padding"]:
        raise Invalid("Padding applies only to automatic margin detection.")
    manual = bounds(args["bounds"]) if args["bounds"] is not None else None
    plan = ExportPlan.original(doc)
    writer = clone_document(doc)
    blank = []
    changed = 0
    for number in pages:
        check()
        page = writer.pages[number - 1]
        view = viewport(page)
        unit = page_unit(page)
        w, h, _ = view
        raster = snapshot.page(number, 0 if manual else 1536)
        require_size(raster, w, h)
        area = manual or _detect(raster, w, h, args["padding"] / unit)
        if area is None:
            blank.append(number)
            continue
        if all(
            isclose(a, b, abs_tol=1e-8) for a, b in zip(area, (0, 0, 1, 1), strict=True)
        ):
            continue
        page.cropbox = _rectangle(view, area, unit)
        previous = plan.pages[number - 1]
        updated = coordinates(page.cropbox)
        if previous[2] != updated:
            changed += 1
            plan.pages[number - 1] = (*previous[:2], updated, *previous[3:])

    writer.write(output)
    data = output.getvalue()
    saved = reader(data)
    report = plan.verify(saved, metadata(doc), xmp(doc))
    with Snapshot(data, digest(data)) as copy:
        for number in pages:
            result = copy.page(number, 256)
            if not isclose(
                page_unit(saved.pages[number - 1]),
                page_unit(doc.pages[number - 1]),
                rel_tol=1e-6,
            ):
                raise Invalid("Cropping changed the physical page scale.")
            require_size(result, *viewport(saved.pages[number - 1])[:2])
    report["checks"].append("displayed_crops")
    report["crop"] = dict(selected=len(pages), changed=changed, blank=blank)
    report["warnings"].append(
        "Cropping only changes the visible area. Hidden content can be recovered."
    )
    return report
