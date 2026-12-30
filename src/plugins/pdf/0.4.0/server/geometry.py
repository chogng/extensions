"""Map cropped, rotated PDF user space to displayed page fractions and back."""

from math import isfinite

from structure import Invalid


def viewport(page):
    x, y, x1, y1 = map(float, page.cropbox)
    mx, my, mx1, my1 = map(float, page.mediabox)
    x, y = max(x, mx), max(y, my)
    w, h = min(x1, mx1) - x, min(y1, my1) - y
    angle = page.rotation % 360
    if not all(map(isfinite, (x, y, w, h))) or w <= 0 or h <= 0 or angle % 90:
        raise Invalid("Unsupported page rotation or visible crop.")
    matrix = {
        0: (1, 0, 0, 1, x, y),
        90: (0, 1, -1, 0, x + w, y),
        180: (-1, 0, 0, -1, x + w, y + h),
        270: (0, -1, 1, 0, x, y + h),
    }[angle]
    return (h, w, matrix) if angle % 180 else (w, h, matrix)


def displayed_bounds(page, rect):
    w, h, (a, b, c, d, e, f) = viewport(page)

    def point(x, y):
        return (a * (x - e) + b * (y - f)) / w, 1 - (c * (x - e) + d * (y - f)) / h

    x, y, X, Y = map(float, rect)
    if not all(map(isfinite, (x, y, X, Y))):
        return None
    p, q = point(x, y), point(X, Y)
    left, top = max(0, min(p[0], q[0])), max(0, min(p[1], q[1]))
    right, bottom = min(1, max(p[0], q[0])), min(1, max(p[1], q[1]))
    if left >= right or top >= bottom:
        return None
    return dict(x=left, y=top, width=right - left, height=bottom - top)
