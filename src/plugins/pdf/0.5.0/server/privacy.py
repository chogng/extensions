"""Inventory and remove selected PDF structures, then verify a fresh rewrite."""

from collections import defaultdict

from pypdf.generic import IndirectObject

from native import Snapshot, check, digest
from preparation import objects, remove_unused, verify_rewrite
from structure import ExportPlan, Invalid, clone_document, metadata, reader, xmp

# Counts are structural indicators. A file annotation can also have a file
# specification and an entry in the document name tree.
_KEYS = {
    "metadata": ("/Metadata", "/PieceInfo", "/LastModified"),
    "attachments": ("/EmbeddedFiles", "/AF", "/Collection", "/EF", "/RF"),
    "actions": ("/JavaScript", "/JS", "/AA", "/OpenAction"),
    "links": ("/URI",),
}
_ACTIONS = (
    "/JavaScript",
    "/Launch",
    "/SubmitForm",
    "/ResetForm",
    "/ImportData",
    "/GoToR",
    "/GoToE",
    "/Rendition",
    "/Sound",
    "/Movie",
    "/RichMediaExecute",
    "/Trans",
    "/Hide",
    "/SetOCGState",
    "/GoTo3DView",
    "/Named",
    "/Thread",
)


def _node(item):
    return item.get_object() if isinstance(item, IndirectObject) else item


def _findings(document, nodes):
    annotations = {
        id(_node(ref)) for page in document.pages for ref in (page.annotations or [])
    }
    for item in nodes:
        if not isinstance(item, dict):
            continue
        kind = _node(item.get("/Type"))
        subtype = _node(item.get("/Subtype"))
        action = _node(item.get("/S"))
        if id(item) in annotations or kind == "/Annot":
            yield "annotations", item, None
        if subtype == "/FileAttachment" or kind == "/EmbeddedFile" or "/EF" in item:
            yield "attachments", item, None
        if subtype == "/Link" or action == "/URI":
            yield "links", item, None
        if kind == "/Metadata":
            yield "metadata", item, None
        if action in _ACTIONS or (
            kind == "/Action" and action not in ("/GoTo", "/URI")
        ):
            yield "actions", item, None
        for group, keys in _KEYS.items():
            for key in keys:
                if key in item:
                    yield group, item, key


def inventory(document):
    """Return counts only. Do not send values, file contents or scripts to the UI."""
    counts = dict(
        metadata=int("/Info" in document.trailer) + int("/ID" in document.trailer),
        attachments=0,
        actions=0,
        links=0,
        annotations=0,
    )
    for group, _, _ in _findings(document, objects(document)):
        counts[group] += 1
    return counts


def _remove(writer, selected, plan):
    nodes = list(objects(writer))
    discard = set()
    for group, item, key in list(_findings(writer, nodes)):
        if group not in selected:
            continue
        if key is None:
            discard.add(id(item))
        else:
            value = _node(item.pop(key))
            # A second reference need not have a standard key. Include the
            # payload itself, even if the optional /EmbeddedFile type is absent.
            if key == "/EF" and isinstance(value, dict):
                discard.update(id(_node(ref)) for ref in value.values())
            if isinstance(value, (dict, list)) or getattr(
                value, "indirect_reference", None
            ):
                discard.add(id(value))
    if "metadata" in selected and writer._info is not None:
        discard.add(id(writer._info))

    # Replies and popups may retain a reference to a removed annotation.
    children = defaultdict(list)
    for item in nodes:
        if isinstance(item, dict) and "/Subtype" in item:
            for key in ("/IRT", "/Parent"):
                if key in item:
                    children[id(item[key])].append(id(item))
    stack = list(discard)
    while stack:
        for child in children.pop(stack.pop(), ()):
            if child not in discard:
                discard.add(child)
                stack.append(child)

    # Adjust only the planned annotation changes. The common export verifier
    # still checks page content, geometry, destinations and retained notes.
    for page, expected in zip(writer.pages, plan.pages, strict=True):
        keep = []
        for ref, entry in zip(page.annotations or [], expected[-1], strict=True):
            obj = _node(ref)
            if id(obj) in discard:
                continue
            if "/A" in obj and id(obj["/A"]) in discard:
                entry = (*entry[:3], None, None, *entry[5:])
            keep.append(entry)
        expected[-1][:] = keep

    if discard:
        for item in nodes:
            if isinstance(item, dict):
                for key, value in list(item.items()):
                    if id(_node(value)) in discard:
                        del item[key]
            elif isinstance(item, list):
                item[:] = [ref for ref in item if id(_node(ref)) not in discard]
    if "metadata" in selected:
        # Clearing the writer slot first would invalidate still-live aliases.
        writer.metadata = None
        writer._file_identifiers = None
    remove_unused(writer)


def sanitize(doc, snapshot, args, output):
    selected = set(args["remove"])
    if len(selected) != len(args["remove"]):
        raise Invalid("Choose each cleanup category only once.")
    before = inventory(doc)
    plan = ExportPlan.original(doc, retain_attachments="attachments" not in selected)
    writer = clone_document(doc)
    _remove(writer, selected, plan)
    writer.write(output)
    data = output.getvalue()
    saved = reader(data)
    verify_rewrite(saved)
    after = inventory(saved)
    if any(after[key] for key in selected):
        raise Invalid("A selected structure remains in the saved copy.")
    info, packet = ({}, None) if "metadata" in selected else (metadata(doc), xmp(doc))
    report = plan.verify(saved, info, packet)
    with Snapshot(data, digest(data)) as copy:
        for number in range(1, len(doc.pages) + 1):
            check()
            original = snapshot.page(number)
            exported = copy.page(number)
            if any(
                original[k] != exported[k]
                for k in ("pageCount", "text", "textTruncated")
            ):
                raise Invalid("Page text changed during cleanup.")
    report["checks"].extend(["privacy_inventory", "no_history", "native_text"])
    report["cleanup"] = dict(before=before, after=after)
    report["warnings"].append(
        "Cleanup only removes selected PDF structures. Page content and image metadata can still disclose information."
    )
    return report
