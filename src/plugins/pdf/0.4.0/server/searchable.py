"""Add an invisible Unicode layer to selected scans, keeping the original artwork."""

from collections import defaultdict
from hashlib import sha256
import re
import unicodedata

from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NullObject,
    NumberObject,
    TextStringObject,
)

from geometry import viewport
from native import Recognizer, Snapshot, check, digest
from structure import ExportPlan, Invalid, metadata, reader, restrictions, xmp


def _dict(**entries):
    return DictionaryObject(
        {NameObject("/" + key): value for key, value in entries.items()}
    )


def _stream(writer, data, *, font=False):
    stream = DecodedStreamObject()
    stream.set_data(data)
    if font:
        stream[NameObject("/Length1")] = NumberObject(len(data))
    return writer._add_object(stream.flate_encode())


def _selection_font():
    """Embed one unpainted, full-em box so bounds never depend on fallback fonts.

    GIDs 0, 1 and 2 represent .notdef, a word-sized selection cell and a
    space. Unicode comes exclusively from the PDF's ToUnicode map.
    """
    from reportlab.pdfbase.ttfonts import TTFontMaker
    from struct import pack

    ttf = TTFontMaker()
    ttf.add(
        "head",
        pack(
            ">4I2H2q4h2H3h",
            65536,
            65536,
            0,
            0x5F0F3CF5,
            3,
            1000,
            3600000000,
            3600000000,
            0,
            -200,
            1000,
            800,
            0,
            8,
            2,
            0,
            0,
        ),
    )
    ttf.add(
        "hhea",
        pack(
            ">I3hH11hH",
            65536,
            800,
            -200,
            0,
            1000,
            0,
            0,
            1000,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1,
        ),
    )
    ttf.add("hmtx", pack(">H3h", 1000, 0, 0, 0))
    ttf.add("maxp", pack(">I14H", 65536, 3, 4, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0))
    cell = pack(
        ">5h2H4B8h",
        1,
        0,
        -200,
        1000,
        800,
        3,
        0,
        1,
        1,
        1,
        1,
        0,
        0,
        1000,
        0,
        -200,
        1000,
        0,
        -1000,
    )
    ttf.add("glyf", cell)
    ttf.add("loca", pack(">4H", 0, 0, len(cell) // 2, len(cell) // 2))
    cmap = pack(
        ">20H",
        4,
        40,
        0,
        6,
        4,
        1,
        2,
        32,
        33,
        65535,
        0,
        32,
        33,
        65535,
        65506,
        65504,
        1,
        0,
        0,
        0,
    )
    ttf.add("cmap", pack(">4HI", 0, 1, 3, 1, 12) + cmap)
    ttf.add("post", pack(">I", 3 << 16) + bytes(28))
    ttf.add(
        "OS/2",
        pack(
            ">Hh3H11h10s4I4s3H3h2H",
            0,
            1000,
            400,
            5,
            0,
            650,
            600,
            0,
            75,
            650,
            600,
            0,
            350,
            50,
            250,
            0,
            bytes(10),
            1,
            0,
            0,
            0,
            b"ASH ",
            64,
            32,
            33,
            800,
            -200,
            0,
            800,
            200,
        ),
    )
    strings = b""
    records = []
    for key, text in [
        (1, "AshOCR"),
        (2, "Regular"),
        (4, "AshOCR Regular"),
        (6, "AshOCR"),
    ]:
        raw = text.encode("utf-16-be")
        records.append(pack(">6H", 3, 1, 1033, key, len(raw), len(strings)))
        strings += raw
    ttf.add(
        "name",
        pack(">3H", 0, len(records), 6 + 12 * len(records))
        + b"".join(records)
        + strings,
    )
    return ttf.makeStream()


def _font(writer, codes):
    """Assign one full-width CID per scalar and map it back to its UTF-16 sequence."""
    if len(codes) > 65534:
        raise Invalid("Too many distinct OCR characters.")
    rows = [
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap",
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
        "/CMapName /AshOCR-UCS def /CMapType 2 def",
        "1 begincodespacerange <0000> <FFFF> endcodespacerange",
    ]
    pairs = [
        f"<{code:04X}> <{text.encode('utf-16-be').hex().upper()}>"
        for text, code in codes.items()
    ]
    for index in range(0, len(pairs), 100):
        group = pairs[index : index + 100]
        rows.extend([f"{len(group)} beginbfchar", *group, "endbfchar"])
    rows.append("endcmap CMapName currentdict /CMap defineresource pop end end")
    cmap = _stream(writer, ("\n".join(rows) + "\n").encode("ascii"))
    name = NameObject("/AshOCR")
    descriptor = writer._add_object(
        _dict(
            Type=NameObject("/FontDescriptor"),
            FontName=name,
            Flags=NumberObject(4),
            FontFile2=_stream(writer, _selection_font(), font=True),
            FontBBox=ArrayObject(map(NumberObject, [0, -200, 1000, 800])),
            ItalicAngle=NumberObject(0),
            Ascent=NumberObject(800),
            Descent=NumberObject(-200),
            CapHeight=NumberObject(800),
            StemV=NumberObject(80),
        )
    )
    cid = writer._add_object(
        _dict(
            Type=NameObject("/Font"),
            Subtype=NameObject("/CIDFontType2"),
            BaseFont=name,
            CIDSystemInfo=_dict(
                Registry=TextStringObject("Adobe"),
                Ordering=TextStringObject("Identity"),
                Supplement=NumberObject(0),
            ),
            FontDescriptor=descriptor,
            DW=NumberObject(1000),
            CIDToGIDMap=_stream(writer, b"\0\0\0\2" + b"\0\1" * (len(codes) - 1)),
        )
    )
    return writer._add_object(
        _dict(
            Type=NameObject("/Font"),
            Subtype=NameObject("/Type0"),
            BaseFont=name,
            Encoding=NameObject("/Identity-H"),
            DescendantFonts=ArrayObject([cid]),
            ToUnicode=cmap,
        )
    )


def _numbers(sequence):
    return " ".join(f"{n:.6f}".rstrip("0").rstrip(".") for n in sequence)


def _runs(words):
    """Align baselines within each OCR line. Keep spaces between separate Latin words."""
    lines = defaultdict(list)
    for word in words:
        lines[word["block"], word["paragraph"], word["line"]].append(word)
    for line in lines.values():
        boxes = [w["bounds"] for w in line]
        top = min(box["y"] for box in boxes)
        bottom = max(box["y"] + box["height"] for box in boxes)
        for index, (word, box) in enumerate(zip(line, boxes, strict=True)):
            value = word["text"]
            x = box["x"]
            width = box["width"]
            spacer = None
            if index + 1 < len(line):
                nxt = line[index + 1]
                gap = nxt["bounds"]["x"] - x - width
                if gap > 0:
                    if not all(
                        "\u3400" <= c <= "\u9fff" for c in (value[-1], nxt["text"][0])
                    ):
                        spacer = (" ", x + width, top, gap, bottom - top)
                    else:
                        width += gap
            yield value, x, top, width, bottom - top
            if spacer:
                yield spacer


def _overlay(writer, page, words, codes):
    """Isolate text before existing streams so graphics-state changes cannot move it."""
    width, height, matrix = viewport(page)
    resources = DictionaryObject(page["/Resources"] if "/Resources" in page else {})
    fonts = DictionaryObject(resources["/Font"] if "/Font" in resources else {})
    resources[NameObject("/Font")] = fonts
    page[NameObject("/Resources")] = resources
    name = "/AshOCR"
    while name in fonts:
        name += "_"
    ops = ["q", _numbers(matrix) + " cm", f"BT {name} 1 Tf 3 Tr"]
    for text, x, y, w, h in _runs(words):
        content = "".join(f"{codes[c]:04X}" for c in text)
        tm = (
            width * w / len(text),
            0,
            0,
            height * h,
            width * x,
            height * (1 - y - h * 0.8),
        )
        ops.append(_numbers(tm) + f" Tm <{content}> Tj")
    ops.append("ET Q\n")
    data = "\n".join(ops).encode("ascii")
    original = page["/Contents"] if "/Contents" in page else []
    if isinstance(original, NullObject):
        original = []
    if not isinstance(original, list):
        original = [page.raw_get("/Contents")]
    page[NameObject("/Contents")] = ArrayObject([_stream(writer, data), *original])
    return fonts, NameObject(name), sha256(data).digest()


def _new_words(words, page):
    # A short native heading can appear in the OCR output too. Avoid adding a
    # second selectable copy anywhere a native glyph covers the same word.
    boxes = [item["bounds"] for item in page["characters"] if item["text"].strip()]
    if page["text"].strip() and not boxes:
        return []

    def overlaps(box):
        return any(
            box["x"] <= n["x"] + n["width"] / 2 <= box["x"] + box["width"]
            and box["y"] <= n["y"] + n["height"] / 2 <= box["y"] + box["height"]
            for n in boxes
        )

    return [word for word in words if not overlaps(word["bounds"])]


def _plain(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def export(source, args, output):
    data, sha = source
    doc = reader(data)
    if restrictions(doc):
        raise Invalid("Use an unsigned, unprotected PDF without interactive forms.")
    pages = args["pages"] or list(range(1, len(doc.pages) + 1))
    if len(set(pages)) != len(pages) or len(pages) > 100 or max(pages) > len(doc.pages):
        raise Invalid("Choose at most 100 distinct pages within the scanned PDF.")
    records = {}
    skipped = []
    codes = {" ": 1}
    with Snapshot(data, sha) as original, Recognizer(args["language"]) as recognizer:
        for number in pages:
            check()
            native = original.page(number)
            if native.get("annotationRestriction"):
                raise Invalid(
                    "A protected or signed document cannot receive a text layer."
                )
            if native["text"].strip() and not (
                native.get("sparseImage") and args["include_mixed"]
            ):
                skipped.append({"page": number, "reason": "existing_text"})
                continue
            raster = original.page(number, 2048, geometry=True)
            result = recognizer.page(raster)
            words = _new_words(result["words"], raster)
            if not words:
                skipped.append({"page": number, "reason": "no_new_words"})
                continue
            for word in words:
                for c in word["text"]:
                    codes.setdefault(c, len(codes) + 1)
            records[number] = (words, raster["imageSha256"], result["confidence"])
    if not records:
        raise Invalid(
            "No new words were recognized. Check the language, existing text or page selection."
        )
    check()
    plan = ExportPlan.original(doc)
    writer = PdfWriter()
    writer.clone_document_from_reader(doc)
    font = _font(writer, codes)
    overlays = {}
    for number, (words, _, _) in records.items():
        fonts, name, overlays[number] = _overlay(
            writer, writer.pages[number - 1], words, codes
        )
        fonts[name] = font
    writer.write(output)
    data = output.getvalue()
    verification = plan.verify(reader(data), metadata(doc), xmp(doc), overlays=overlays)
    processed = []
    with Snapshot(data, digest(data)) as copy:
        for number, (words, old_image, confidence) in records.items():
            after = copy.page(number, 2048, geometry=True)
            if after["imageSha256"] != old_image:
                raise Invalid(f"OCR changed the visible image of page {number}.")
            text = _plain(after["text"])
            if (
                after["textTruncated"]
                or not text
                or any(_plain(w["text"]) not in text for w in words)
            ):
                raise Invalid(f"The OCR text could not be read back on page {number}.")
            processed.append(dict(page=number, words=len(words), confidence=confidence))
    verification["checks"].extend(
        ["invisible_layer", "visible_pixels", "recognized_text"]
    )
    verification.update(ocr_pages=processed, skipped_pages=skipped)
    return len(doc.pages), verification
