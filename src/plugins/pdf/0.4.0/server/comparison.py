"""Align physical pages before comparing native text and rendered pixels."""

from dataclasses import dataclass
from difflib import SequenceMatcher
from hashlib import blake2b
from io import BytesIO
import json
import re
import unicodedata

from PIL import Image, ImageChops

from native import Snapshot, check, citation
from structure import Invalid, reader

DIMENSION = 1024
MAX_PAIRS = 60000
MAX_ROWS = 40
MAX_TOKENS = 3000

# Tokenize CJK even without spaces. Keep punctuation changes and fold layout whitespace.
_TOKEN = re.compile(
    r"[\u3400-\u9fff\uf900-\ufaff\u3040-\u30ff]|[^\W_\u3400-\u9fff\uf900-\ufaff\u3040-\u30ff]+|[^\s]",
    re.UNICODE,
)


def _tokens(value):
    return _TOKEN.findall(unicodedata.normalize("NFC", value).replace("\u00ad", ""))


@dataclass(frozen=True)
class Page:
    number: int
    text: bytes
    image: str
    size: tuple
    samples: frozenset
    thumbnail: bytes
    truncated: bool

    @property
    def key(self):
        return self.text, self.image, self.size


def _rgb(raster):
    with Image.open(BytesIO(raster["png"])) as image:
        return image.convert("RGB")


def _index(snapshot, count):
    pages = []
    for n in range(1, count + 1):
        text = snapshot.page(n)
        image = snapshot.page(n, DIMENSION)
        words = _tokens(text["text"])
        thumbnail = (
            _rgb(image).convert("L").resize((12, 12), Image.Resampling.BOX).tobytes()
        )
        tokens = words[:: max(1, len(words) // 128)][:128]
        pages.append(
            Page(
                n,
                blake2b("\0".join(words).encode(), digest_size=16).digest(),
                image["imageSha256"],
                (image["widthPoints"], image["heightPoints"]),
                frozenset(hash(token.casefold()) for token in tokens),
                thumbnail,
                text["textTruncated"],
            )
        )
    return pages


def _cost(a, b):
    if a.key == b.key:
        return 0
    if a.text == b.text and a.samples:
        return 0.12
    visual = sum(abs(p - q) for p, q in zip(a.thumbnail, b.thumbnail)) / len(
        a.thumbnail
    )
    common = 2 * len(a.samples & b.samples) / max(1, len(a.samples) + len(b.samples))
    if not a.samples and not b.samples:
        return 0.45 + min(1, visual / 36)
    return 1.3 - common + min(0.35, visual / 96)


def _gap(left, right):
    """Use bounded weighted sequence alignment between exact anchors."""
    if not left or not right:
        return [(p, None) for p in left] + [(None, p) for p in right]
    if len(left) * len(right) > MAX_PAIRS:
        # The caller marks positional pairing of a large unanchored block.
        from itertools import zip_longest

        return list(zip_longest(left, right))
    prior = list(range(len(right) + 1))
    moves = []
    for i, a in enumerate(left, 1):
        check()
        row = [i]
        direction = bytearray()
        for j, b in enumerate(right, 1):
            costs = (prior[j - 1] + _cost(a, b), prior[j] + 1, row[-1] + 1)
            best = min(costs)
            row.append(best)
            direction.append(costs.index(best))
        moves.append(direction)
        prior = row
    pairs = []
    i, j = len(left), len(right)
    while i or j:
        step = moves[i - 1][j - 1] if i and j else 1 if i else 2
        pairs.append(
            (left[i - 1] if step != 2 else None, right[j - 1] if step != 1 else None)
        )
        i -= step != 2
        j -= step != 1
    return list(reversed(pairs))


def _align(first, second):
    warnings = []
    pairs = []
    # Exact anchors keep a one-page insertion from shifting the rest of the file.
    matcher = SequenceMatcher(
        None, [p.key for p in first], [p.key for p in second], autojunk=False
    )
    for mode, i, j, a, b in matcher.get_opcodes():
        if mode == "equal":
            pairs.extend(zip(first[i:j], second[a:b], strict=True))
        else:
            if (j - i) * (b - a) > MAX_PAIRS:
                warnings.append(
                    f"Large unmatched block at pages {i + 1} and {a + 1} was paired by position."
                )
            pairs.extend(_gap(first[i:j], second[a:b]))
    return pairs, warnings


def _excerpt(tokens):
    value = " ".join(tokens)
    value = re.sub(r"(?<=[\u3400-\u9fff]) (?=[\u3400-\u9fff])", "", value)
    return value[:240] + ("\u2026" if len(value) > 240 else "")


def _edits(left, right):
    a, b = _tokens(left), _tokens(right)
    partial = max(len(a), len(b)) > MAX_TOKENS

    # Keep both ends on long pages and always signal bounded detail.
    def trim(tokens):
        if len(tokens) <= MAX_TOKENS:
            return tokens
        return tokens[: MAX_TOKENS // 2] + tokens[-MAX_TOKENS // 2 :]

    a, b = trim(a), trim(b)
    result = []
    for op, i, j, start, end in SequenceMatcher(
        None, a, b, autojunk=False
    ).get_opcodes():
        if op == "equal":
            continue
        if len(result) == 8:
            return result, True
        old, new = _excerpt(a[i:j]), _excerpt(b[start:end])
        partial |= old.endswith("\u2026") or new.endswith("\u2026")
        result.append(dict(before=old, after=new))
    return result, partial


def _pixels(first, second):
    """Find connected changed tiles, then trim each box to the exact mask."""
    size = first.size
    if second.size != size:
        second = second.resize(size, Image.Resampling.LANCZOS)
    channels = ImageChops.difference(first, second).split()
    difference = ImageChops.lighter(channels[0], ImageChops.lighter(*channels[1:]))
    # Suppress antialiasing noise around substantial edits, but never report a
    # changed page with no location when the only edit is a faint mark.
    threshold = 12 if difference.getextrema()[1] > 12 else 0
    mask = difference.point(lambda v: 255 if v > threshold else 0)
    count = mask.histogram()[255]
    if not count:
        return 0, []
    width, height = size
    edge = 32
    cells = set()
    for x in range(0, width, edge):
        for y in range(0, height, edge):
            if mask.crop((x, y, x + edge, y + edge)).getbbox():
                cells.add((x, y))
    boxes = []
    while cells:
        todo = [cells.pop()]
        points = []
        while todo:
            x, y = todo.pop()
            points.append((x, y))
            for dx in (-edge, 0, edge):
                for dy in (-edge, 0, edge):
                    neighbor = x + dx, y + dy
                    if neighbor in cells:
                        cells.remove(neighbor)
                        todo.append(neighbor)
        x, y = map(min, zip(*points))
        X, Y = map(max, zip(*points))
        a, b, c, d = mask.crop((x, y, X + edge, Y + edge)).getbbox()
        boxes.append((x + a, y + b, x + c, y + d))
    if len(boxes) > 12:
        boxes = [mask.getbbox()]
    return count, [
        dict(x=x / width, y=y / height, width=(X - x) / width, height=(Y - y) / height)
        for x, y, X, Y in sorted(boxes, key=lambda b: (b[1], b[0]))
    ]


def _detail(a, b, left, right):
    before = a.number if a else None
    after = b.number if b else None
    kind = "added" if not a else "removed" if not b else "changed"
    text = not a or not b or a.text != b.text
    dimensions = bool(a and b and a.size != b.size)
    edits = []
    clipped = bool(a and a.truncated or b and b.truncated)
    if text:
        edits, partial = _edits(
            left.page(before)["text"] if a else "",
            right.page(after)["text"] if b else "",
        )
        clipped |= partial
    pixels = 0
    boxes = []
    if a and b and a.image != b.image:
        pixels, boxes = _pixels(
            _rgb(left.page(before, DIMENSION)), _rgb(right.page(after, DIMENSION))
        )
    if dimensions or not a or not b:
        boxes = [dict(x=0, y=0, width=1, height=1)]
    first = boxes[0] if boxes else None
    return dict(
        kind=kind,
        before_page=before,
        after_page=after,
        text_changed=text,
        visual_changed=bool(boxes),
        size_changed=dimensions,
        changed_pixels=pixels,
        regions=boxes,
        text_edits=edits,
        detail_truncated=clipped,
        before_citation=citation(left.sha, before, first) if a else None,
        after_citation=citation(right.sha, after, first) if b else None,
    )


def compare(sources, offset):
    counts = [len(reader(data).pages) for data, _ in sources]
    with Snapshot(*sources[0]) as left, Snapshot(*sources[1]) as right:
        first = _index(left, counts[0])
        second = _index(right, counts[1])
        pairs, warnings = _align(first, second)
        limited = sum(p.truncated for p in first + second)
        if limited:
            warnings.append(
                f"Native text was truncated on {limited} pages. Check the images."
            )
        changed = [(a, b) for a, b in pairs if not a or not b or a.key != b.key]
        if offset > len(changed):
            raise Invalid("Invalid comparison offset.")
        results = []
        budget = 160 * 1024
        for a, b in changed[offset : offset + MAX_ROWS]:
            check()
            record = _detail(a, b, left, right)
            budget -= len(json.dumps(record).encode())
            if budget < 0 and results:
                break
            results.append(record)
        end = offset + len(results)
        return dict(
            sha256=left.sha,
            revision_sha256=right.sha,
            saved_only=True,
            before_pages=counts[0],
            after_pages=counts[1],
            unchanged=len(pairs) - len(changed),
            added=sum(a is None for a, b in changed),
            removed=sum(b is None for a, b in changed),
            changed=sum(a is not None and b is not None for a, b in changed),
            changes=results,
            next_offset=end if end < len(changed) else None,
            pixel_dimension=DIMENSION,
            warnings=warnings,
        )
