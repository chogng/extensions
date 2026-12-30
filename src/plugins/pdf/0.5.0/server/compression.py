"""Bounded original-source attempts with a structural and visual quality check."""

import io

from PIL import Image, ImageChops, ImageStat
from pypdf.errors import PdfReadError
from pypdf.generic import (
    DecodedStreamObject,
    EncodedStreamObject,
    IndirectObject,
    NameObject,
    NumberObject,
    StreamObject,
)

from native import Snapshot, check, digest
from preparation import objects, remove_unused, rgb, verify_rewrite
from structure import ExportPlan, Invalid, clone_document, metadata, reader, xmp

# Long edge and JPEG quality. Try higher fidelity first and stop at the target.
_PROFILES = ((2400, 90), (1800, 80), (1350, 65), (960, 48))
_UNSUPPORTED = (
    "/Decode",
    "/ImageMask",
    "/Mask",
    "/SMask",
    "/SMaskInData",
    "/Alternates",
    "/F",
    "/OPI",
    "/Matte",
)
_FILTERS = (
    "/FlateDecode",
    "/DCTDecode",
    "/ASCII85Decode",
    "/ASCIIHexDecode",
    "/RunLengthDecode",
)


def _color_mode(stream):
    if "/ColorSpace" not in stream:
        return None
    color = stream["/ColorSpace"]
    if isinstance(color, list) and len(color) == 2 and color[0] == "/ICCBased":
        profile = color[1].get_object()
        if "/Range" in profile or profile.get("/N") not in (1, 3):
            return None
        expected = "/DeviceRGB" if profile["/N"] == 3 else "/DeviceGray"
        if profile.get("/Alternate", expected) != expected:
            return None
        # Re-encode samples in their original channels. The PDF's ICC profile
        # stays bound to the replacement image, with no RGB conversion.
        color = expected
    if color == "/DeviceRGB":
        return "RGB"
    if color == "/DeviceGray":
        return "L"
    return None


def _eligible(stream):
    if (
        stream.get("/Subtype") != "/Image"
        or stream.get("/BitsPerComponent") != 8
        or not _color_mode(stream)
        or any(k in stream for k in _UNSUPPORTED)
    ):
        return False
    w, h = int(stream["/Width"]), int(stream["/Height"])
    filters = stream["/Filter"] if "/Filter" in stream else []
    return (
        0 < w <= 32768
        and 0 < h <= 32768
        and 4096
        <= w * h
        <= (20_000_000 if _color_mode(stream) == "RGB" else 32_000_000)
        and all(
            f in _FILTERS for f in (filters if isinstance(filters, list) else [filters])
        )
    )


def _jpeg(stream, profile):
    # Leave masks, indexed palettes, CMYK and unsupported encodings untouched.
    edge, quality = profile
    size = (int(stream["/Width"]), int(stream["/Height"]))
    mode = _color_mode(stream)
    raw = stream.get_data()
    filters = stream["/Filter"] if "/Filter" in stream else []
    if "/DCTDecode" in (filters if isinstance(filters, list) else [filters]):
        image = Image.open(io.BytesIO(raw), formats=["JPEG"])
        if image.size != size or image.mode != mode:
            image.close()
            return None
    else:
        if len(raw) != size[0] * size[1] * (3 if mode == "RGB" else 1):
            return None
        image = Image.frombytes(mode, size, raw)
    with image:
        image.thumbnail((edge, edge), Image.Resampling.LANCZOS)
        compressed = io.BytesIO()
        image.save(compressed, format="JPEG", quality=quality, optimize=True)
        replacement = EncodedStreamObject()
        replacement.update(stream)
        replacement.pop("/DecodeParms", None)
        replacement[NameObject("/Width")] = NumberObject(image.width)
        replacement[NameObject("/Height")] = NumberObject(image.height)
        replacement[NameObject("/Filter")] = NameObject("/DCTDecode")
        replacement._data = compressed.getvalue()
        return replacement


def _lossless(stream):
    if "/F" in stream or "/DecodeParms" in stream or len(stream._data) < 96:
        return None
    if "/Filter" not in stream:
        return stream.flate_encode(level=9)
    filters = stream["/Filter"]
    if not isinstance(filters, list):
        filters = [filters]
    if all(f in _FILTERS and f != "/DCTDecode" for f in filters):
        decoded = DecodedStreamObject()
        decoded.update(stream)
        del decoded["/Filter"]
        decoded.set_data(stream.get_data())
        return decoded.flate_encode(level=9)
    if (
        len(filters) > 1
        and filters[-1] == "/DCTDecode"
        and all(f in _FILTERS and f != "/DCTDecode" for f in filters[:-1])
    ):
        # Drop transport wrappers while keeping the exact JPEG bytes.
        encoded = EncodedStreamObject()
        encoded.update(stream)
        encoded[NameObject("/Filter")] = NameObject("/DCTDecode")
        encoded._data = stream.get_data()
        return encoded
    return None


def _share_streams(writer):
    # Merge only byte-identical streams. A whole-document deduplicator can
    # also coalesce distinct annotations and needs every stream decoded.
    seen = {}
    aliases = {}
    for stream in objects(writer):
        if not isinstance(stream, StreamObject) or not stream.indirect_reference:
            continue
        if set(stream) - {"/Filter", "/Length1"} and not _eligible(stream):
            continue
        if "/StructParent" in stream or "/ID" in stream:
            continue
        raw = io.BytesIO()
        stream.write_to_stream(raw)
        key = digest(raw.getvalue())
        first = seen.setdefault(key, stream.indirect_reference)
        if first != stream.indirect_reference:
            aliases[stream.indirect_reference] = first
    if not aliases:
        return
    for parent in objects(writer):
        for key, value in (
            parent.items() if isinstance(parent, dict) else enumerate(parent)
        ):
            if isinstance(value, IndirectObject) and value in aliases:
                parent[key] = aliases[value]


def _attempt(doc, profile, sink):
    writer = clone_document(doc)
    images = eligible = jpeg = 0
    # A separate alpha plane can look like a plain grayscale photo. Resolve
    # mask references first, even when a mask is shared or precedes its owner.
    streams = [
        obj
        for obj in objects(writer)
        if isinstance(obj, StreamObject) and obj.indirect_reference
    ]
    masks = {
        ref
        for stream in streams
        for key in ("/SMask", "/Mask")
        if isinstance(ref := stream.get(key), IndirectObject)
    }
    for stream in streams:
        check()
        best = stream
        encoded = None
        try:
            if stream.indirect_reference not in masks and _eligible(stream):
                eligible += 1
                if profile:
                    encoded = _jpeg(stream, profile)
                    if encoded and len(encoded._data) < len(best._data):
                        best = encoded
            packed = _lossless(stream)
            if packed is not None and len(packed._data) + 24 < len(best._data):
                best = packed
        except (
            OSError,
            ValueError,
            OverflowError,
            Image.DecompressionBombError,
            PdfReadError,
        ):
            # A resource which cannot be optimized is left intact.
            continue
        finally:
            if isinstance(stream, EncodedStreamObject):
                stream.decoded_self = None
        if best is not stream:
            writer._replace_object(stream.indirect_reference, best)
            images += stream.get("/Subtype") == "/Image"
            jpeg += best is encoded
    if not profile or jpeg:
        _share_streams(writer)
        remove_unused(writer)
        writer.write(sink)
    return eligible, images, bool(jpeg)


def _verify(doc, snapshot, plan, data, lossy):
    saved = reader(data)
    verify_rewrite(saved)
    report = plan.verify(saved, metadata(doc), xmp(doc))
    with Snapshot(data, digest(data)) as copy:
        for page in range(1, len(doc.pages) + 1):
            check()
            a = snapshot.page(page, 640, geometry=True)
            b = copy.page(page, 640, geometry=True)
            if any(
                a[k] != b[k]
                for k in ("width", "height", "text", "textTruncated", "pageCount")
            ):
                raise Invalid("Compression changed the text or page dimensions.")
            if a["imageSha256"] != b["imageSha256"]:
                if not lossy:
                    raise Invalid("Lossless compression changed the rendered page.")
                diff = ImageStat.Stat(ImageChops.difference(rgb(a), rgb(b)))
                if max(diff.mean) > 12 or max(diff.rms) > 30:
                    raise Invalid("Too much visible change in a compressed page.")
    report["checks"].extend(["native_text", "rendered_pages", "no_history"])
    return report


def compress(doc, snapshot, args, output):
    target = args["target_bytes"]
    original = snapshot.data
    best = original
    attempts = changed = 0
    lossy = False
    plan = ExportPlan.original(doc)
    report = None
    profiles = (_PROFILES if target else (_PROFILES[1],)) if args["allow_lossy"] else ()
    for profile in (None, *profiles):
        check()
        attempts += 1
        try:
            with type(output)() as candidate:
                eligible, images, used_jpeg = _attempt(doc, profile, candidate)
                if 0 < candidate.tell() < len(best):
                    data = candidate.getvalue()
                    proof = _verify(doc, snapshot, plan, data, used_jpeg)
                    best, report, changed, lossy = data, proof, images, used_jpeg
                if not eligible or (target and len(best) <= target):
                    break
        except (Invalid, PdfReadError):
            # Output limits and failed quality checks never evict a better copy.
            check()
    unchanged = best is original
    met = not target or len(best) <= target
    if unchanged:
        report = dict(
            checks=["original_sha256"],
            warnings=[
                "No smaller verified PDF was found. The new file is identical to the original."
            ],
        )
    if not met:
        report["warnings"].append("The requested size could not be reached.")
    if lossy:
        report["warnings"].append(
            "Image quality was reduced. Review small print before sharing."
        )
    report["compression"] = dict(
        input_bytes=len(original),
        output_bytes=len(best),
        target_bytes=target,
        attempts=attempts,
        images=changed,
        lossy=lossy,
        target_met=met,
        unchanged=unchanged,
    )
    output.write(best)
    return report
