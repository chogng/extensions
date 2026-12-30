"""Detect ruled grids and repeated column alignments in a PDF text layer."""

from bisect import bisect_right
from collections import defaultdict
from math import isfinite


def point(matrix, x, y):
    a, b, c, d, e, f = matrix
    return round(a * x + c * y + e, 1), round(b * x + d * y + f, 1)


def geometry(page):
    words = []
    horizontal = defaultdict(set)
    vertical = defaultdict(set)
    last = None
    segments = 0
    characters = 0

    def text(value, cm, tm, _font, _size):
        nonlocal characters
        value = value.strip()
        if value:
            characters += len(value)
            if len(words) >= 12000 or characters > 250000:
                raise ValueError("Page text limit")
            x, y = point(cm, tm[4], tm[5])
            if isfinite(x) and isfinite(y):
                words.append((x, y, value))

    def line(a, b):
        nonlocal segments
        segments += 1
        if segments > 20000:
            raise ValueError("Page line limit")
        x, y = a
        right, top = b
        if y == top and abs(right - x) > 3:
            horizontal[tuple(sorted((x, right)))].add(y)
        if x == right and abs(top - y) > 3:
            vertical[tuple(sorted((y, top)))].add(x)

    def before(op, args, cm, _tm):
        nonlocal last
        if op in (b"m", b"l") and len(args) == 2:
            end = point(cm, *map(float, args))
            if op == b"l" and last is not None:
                line(last, end)
            last = end
        elif op == b"re" and len(args) == 4:
            x, y, w, h = map(float, args)
            corners = [
                point(cm, a, b)
                for a, b in ((x, y), (x + w, y), (x + w, y + h), (x, y + h))
            ]
            for a, b in zip(corners, corners[1:] + corners[:1]):
                line(a, b)
            last = None
        elif op not in (b"c", b"v", b"y"):
            last = None

    page.extract_text(visitor_text=text, visitor_operand_before=before)
    # Join runs of cell borders with the same endpoints into a table perimeter.
    spans = defaultdict(list)
    for (bottom, top), columns in vertical.items():
        if len(columns) >= 3:
            spans[tuple(sorted(columns))].append((bottom, top))
    for columns, bands in spans.items():
        if len(bands) < 2:
            continue
        bands.sort()
        begin, end = bands[0]
        for low, high in bands[1:]:
            if abs(end - low) <= 0.5:
                end = high
            else:
                if end > begin:
                    vertical[begin, end].update(columns)
                begin, end = low, high
        vertical[begin, end].update(columns)
    for (bottom, top), columns in vertical.items():
        if len(columns) >= 3:
            xs = sorted(columns)
            edges = [horizontal.get((a, b), set()) for a, b in zip(xs, xs[1:])]
            if all(edges):
                horizontal[xs[0], xs[-1]].update(set.intersection(*edges))
    return sorted(words, key=lambda item: (-item[1], item[0])), horizontal, vertical


def ruled(words, horizontal, vertical):
    # Index boundaries by span. Neighboring rows may have identical widths.
    for (bottom, top), columns in vertical.items():
        if len(columns) < 3:
            continue
        xs = sorted(columns)
        ys = sorted(
            y
            for y in horizontal.get((xs[0], xs[-1]), ())
            if bottom - 0.5 <= y <= top + 0.5
        )
        if len(ys) < 3 or abs(ys[0] - bottom) > 0.5 or abs(ys[-1] - top) > 0.5:
            continue
        if (len(xs) - 1) * (len(ys) - 1) > 10000:
            raise ValueError("Grid size limit")
        rows = [[""] * (len(xs) - 1) for _ in range(len(ys) - 1)]
        for x, y, value in words:
            col = bisect_right(xs, x) - 1
            row = len(ys) - 1 - bisect_right(ys, y)
            if 0 <= col < len(xs) - 1 and 0 <= row < len(rows):
                rows[row][col] = (rows[row][col] + " " + value).strip()
        if any(any(row) for row in rows):
            yield {"method": "grid", "rows": rows, "edges": (xs, ys)}


def aligned(words):
    lines = []
    for x, y, value in words:
        if not lines or lines[-1][0] - y > 2:
            lines.append((y, []))
        lines[-1][1].append((x, value))
    anchors = []
    rows = []
    last = None
    for y, items in lines:
        items.sort()
        xs = [x for x, _ in items]
        if last is not None and (
            last - y > 42
            or len(xs) != len(anchors)
            or any(abs(a - b) > 4 for a, b in zip(anchors, xs))
        ):
            if len(rows) >= 2:
                yield {"method": "alignment", "rows": rows}
            rows = []
        if 2 <= len(xs) <= 50 and all(b - a >= 12 for a, b in zip(xs, xs[1:])):
            if not rows:
                anchors = xs
            rows.append([v for _, v in items])
        last = y
    if len(rows) >= 2:
        yield {"method": "alignment", "rows": rows}


def cell_locations(page, edges, citation, budget):
    """Project real grid borders through the crop and clockwise page rotation."""
    media, crop = page.mediabox, page.cropbox
    x0, y0 = max(media.left, crop.left), max(media.bottom, crop.bottom)
    x1, y1 = min(media.right, crop.right), min(media.top, crop.top)
    rotation = page.rotation % 360
    if x0 >= x1 or y0 >= y1 or rotation not in (0, 90, 180, 270):
        return [], True

    def display(x, y):
        dx = (x - x0) / (x1 - x0)
        dy = (y - y0) / (y1 - y0)
        return {
            0: (dx, 1 - dy),
            90: (dy, dx),
            180: (1 - dx, dy),
            270: (1 - dy, 1 - dx),
        }[rotation]

    def unit(v):
        return round(min(1, max(0, v)) * 1000000)

    xs, ys = edges
    rows = []
    for i in range(len(ys) - 1, 0, -1):
        if budget < len(xs) - 1:
            return rows, True
        row = []
        for left, right in zip(xs, xs[1:]):
            a, b = display(left, ys[i - 1])
            c, d = display(right, ys[i])
            x_min, x_max = sorted((unit(a), unit(c)))
            y_min, y_max = sorted((unit(b), unit(d)))
            if x_min >= x_max or y_min >= y_max:
                row.append(None)
            else:
                row.append(
                    {
                        "bounds": {
                            "x": x_min / 1000000,
                            "y": y_min / 1000000,
                            "width": (x_max - x_min) / 1000000,
                            "height": (y_max - y_min) / 1000000,
                        },
                        "citation": citation + f"&rect={x_min},{y_min},{x_max},{y_max}",
                    }
                )
        budget -= len(row)
        rows.append(row)
    return rows, False


def extract(page, citation):
    words, horizontal, vertical = geometry(page)
    tables = []
    cells = chars = 0
    truncated = False
    location_budget = 1024
    for candidates in (ruled(words, horizontal, vertical), aligned(words)):
        for table in candidates:
            rows = table["rows"]
            cells += len(rows) * len(rows[0])
            chars += sum(len(value) for row in rows for value in row)
            if len(tables) >= 20 or cells > 10000 or chars > 80000:
                truncated = True
                break
            if table["method"] == "grid":
                locations, partial = cell_locations(
                    page, table.pop("edges"), citation, location_budget
                )
                table["cell_locations"] = locations
                table["locations_truncated"] = partial
                location_budget -= sum(map(len, locations))
            tables.append(table)
        if tables or truncated:
            break
    return {
        "tables": tables,
        "truncated": truncated,
        "text_layer": bool(words),
        "notice": "Review candidate cells against the page image. Merged cells and reading order may be ambiguous. For scans use the separate ocr tool.",
    }
