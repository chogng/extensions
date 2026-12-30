"""Build a new document exclusively from redacted display pixels."""

from collections import defaultdict
from math import ceil, floor, isclose

from PIL import Image, ImageDraw, ImageStat
from pypdf import PdfWriter
from pypdf.generic import (
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    NumberObject,
)

from geometry import viewport
from native import Snapshot, check, digest
from preparation import (
    bounds,
    page_unit,
    remove_unused,
    require_size,
    rgb,
    verify_rewrite,
)
from structure import Invalid, MAX_BYTES, reader

EDGE = 2048


def _mask(image, rect):
    # Outward rounding includes antialiased edges at fractional pixel boundaries.
    x, y, right, bottom = rect
    image.paste(
        (0, 0, 0),
        (
            max(0, floor(x * image.width) - 1),
            max(0, floor(y * image.height) - 1),
            min(image.width, ceil(right * image.width) + 1),
            min(image.height, ceil(bottom * image.height) + 1),
        ),
    )


def _image(pixels):
    stream = DecodedStreamObject()
    stream.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(pixels.width),
            NameObject("/Height"): NumberObject(pixels.height),
            NameObject("/BitsPerComponent"): NumberObject(8),
            NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
        }
    )
    stream.set_data(pixels.tobytes())
    return stream.flate_encode(level=6)


def _paint(width, height):
    return f"q\n{width:.6f} 0 0 {height:.6f} 0 0 cm\n/PageImage Do\nQ\n".encode("ascii")


def _check_masks(samples, dimensions, areas):
    # Verify the union of the requested rectangles against decoded output,
    # independently of the painter and its extra pixel of edge padding.
    width, height = dimensions
    with (
        Image.new("L", dimensions) as mask,
        Image.frombytes("RGB", dimensions, samples) as page,
    ):
        draw = ImageDraw.Draw(mask)
        for x, y, right, bottom in areas:
            draw.rectangle(
                (
                    int(x * width),
                    int(y * height),
                    ceil(right * width) - 1,
                    ceil(bottom * height) - 1,
                ),
                fill=255,
            )
        if ImageStat.Stat(page, mask).extrema != [(0, 0)] * 3:
            raise Invalid("A requested area is not completely black in the saved copy.")


def _verify(data, expected, marks):
    # The copy has a fixed, positive allowlist. A text extraction check alone
    # would miss old objects, hidden image layers and embedded files.
    saved = reader(data)
    verify_rewrite(saved)
    if (
        len(saved.pages) != len(expected)
        or set(saved.trailer) != {"/Root", "/Size"}
        or set(saved.root_object) != {"/Type", "/Pages"}
        or set(saved.root_object["/Pages"]) != {"/Type", "/Count", "/Kids"}
    ):
        raise Invalid("Unexpected document structure in the redacted copy.")
    with Snapshot(data, digest(data)) as copy:
        for i, (page, (size, unit, dimensions, encoded, decoded)) in enumerate(
            zip(saved.pages, expected, strict=True), 1
        ):
            check()
            keys = {"/Type", "/Parent", "/MediaBox", "/Resources", "/Contents"}
            if unit != 1:
                keys.add("/UserUnit")
            if (
                set(page) != keys
                or not isclose(page_unit(page), unit, rel_tol=1e-6)
                or set(page["/Resources"]) != {"/XObject"}
                or set(page["/Resources"]["/XObject"]) != {"/PageImage"}
                or page["/Contents"].get_data() != _paint(*size)
                or set(page["/Contents"])
            ):
                raise Invalid("Unexpected page content in the redacted copy.")
            image = page["/Resources"]["/XObject"]["/PageImage"]
            if (
                set(image)
                != {
                    "/Type",
                    "/Subtype",
                    "/Width",
                    "/Height",
                    "/BitsPerComponent",
                    "/ColorSpace",
                    "/Filter",
                }
                or image["/Subtype"] != "/Image"
                or image["/Filter"] != "/FlateDecode"
                or image["/ColorSpace"] != "/DeviceRGB"
                or image["/BitsPerComponent"] != 8
                or (image["/Width"], image["/Height"]) != dimensions
                or digest(image._data) != encoded
                or digest(image.get_data()) != decoded
            ):
                raise Invalid("Saved page pixels differ from the redacted image.")
            if i in marks:
                _check_masks(image.get_data(), dimensions, marks[i])
            image.decoded_self = None
            result = copy.page(i, 256, geometry=True)
            require_size(result, *size)
            if (
                result["text"]
                or result["annotations"]
                or result["textTruncated"]
                or result["annotationsTruncated"]
            ):
                raise Invalid("Text or annotations remain in the redacted copy.")


def redact(doc, snapshot, args, output):
    marks = defaultdict(list)
    for region in args["regions"]:
        if region["page"] > len(doc.pages):
            raise Invalid("A redaction lies outside the document.")
        marks[region["page"]].append(bounds(region["bounds"]))
    # No original object, annotation or stream is cloned into this writer.
    writer = PdfWriter()
    writer.metadata = None
    expected = []
    images = {}
    total = 0
    for number, page in enumerate(doc.pages, 1):
        check()
        w, h, _ = viewport(page)
        unit = page_unit(page)
        raster = snapshot.page(number, EDGE)
        require_size(raster, w, h)
        pixels = rgb(raster)
        for rect in marks.get(number, ()):
            _mask(pixels, rect)
        decoded = digest(pixels.tobytes())
        key = (pixels.size, decoded)
        if key not in images:
            stream = _image(pixels)
            total += len(stream._data)
            if total > MAX_BYTES:
                raise Invalid(
                    "The image-only copy exceeds 64 MiB. Extract fewer pages and try again."
                )
            images[key] = (writer._add_object(stream), digest(stream._data))
        ref, encoded = images[key]
        target = writer.add_blank_page(width=w, height=h)
        if unit != 1:
            writer.pdf_header = "%PDF-1.6"
            target[NameObject("/UserUnit")] = FloatObject(unit)
        target[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/XObject"): DictionaryObject({NameObject("/PageImage"): ref})}
        )
        contents = DecodedStreamObject()
        contents.set_data(_paint(w, h))
        target[NameObject("/Contents")] = writer._add_object(contents)
        expected.append(((w, h), unit, pixels.size, encoded, decoded))
    remove_unused(writer)
    writer.write(output)
    _verify(output.getvalue(), expected, marks)
    return dict(
        checks=[
            "fresh_document",
            "image_only",
            "masked_pixels",
            "no_native_text",
            "no_annotations",
            "no_history",
        ],
        warnings=[
            "All pages are images. Text, links, layers, metadata and attachments were discarded. Check all visible content outside the marked areas."
        ],
        redaction=dict(regions=len(args["regions"]), pages=sorted(marks)),
    )
