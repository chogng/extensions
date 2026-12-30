"""Plan page transformations using the original document, then verify the saved copy."""

import hashlib
import io
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import PurePath

MAX_BYTES = 64 * 1024 * 1024
MAX_PAGES = 2000


class Invalid(Exception):
    pass


def unencrypted_document(data):
    from pypdf import PdfReader
    from pypdf.errors import DependencyError

    try:
        doc = PdfReader(io.BytesIO(data), strict=True)
    except DependencyError as error:
        # pypdf may require its optional AES provider before is_encrypted is
        # accessible. Report the restriction and leave the document unopened.
        if "AES" not in str(error):
            raise
        return None
    return None if doc.is_encrypted else doc


def reader(data):
    doc = unencrypted_document(data)
    if doc is None:
        raise Invalid("Encrypted PDFs cannot be processed.")
    if not 1 <= len(doc.pages) <= MAX_PAGES:
        raise Invalid("Use a PDF with 1–2000 pages.")
    return doc


def clone_document(doc):
    from pypdf import PdfWriter

    writer = PdfWriter(clone_from=doc)
    # clone_from can reset the header to 1.3 even when the original uses
    # newer constructs such as optional content or transparent images.
    writer.pdf_header = max(writer.pdf_header, doc.pdf_header)
    return writer


def restrictions(doc):
    root = doc.root_object
    reasons = []
    if "/AcroForm" in root:
        reasons.append("form")
    if "/Perms" in root:
        reasons.append("permissions")
    if "/AcroForm" in root and (
        int(root["/AcroForm"].get("/SigFlags", 0)) & 1
        or any(f.get("/FT") == "/Sig" for f in (doc.get_fields() or {}).values())
    ):
        reasons.append("signature")
    return reasons


def metadata(doc):
    return {str(k): str(v.get_object()) for k, v in (doc.metadata or {}).items()}


def local_target(annotation):
    if "/Dest" in annotation:
        return annotation, "/Dest"
    if "/A" in annotation and annotation["/A"].get("/S") == "/GoTo":
        return annotation["/A"], "/D"
    return None, None


def resolve_named_links(doc, pages, destinations):
    """Bind links to source pages before pypdf combines the name trees."""
    from pypdf.generic import NameObject

    for index in pages:
        for ref in doc.pages[index].annotations or []:
            container, key = local_target(ref.get_object())
            if container is None or key not in container:
                continue
            target = container[key]
            if isinstance(target, str):
                named = destinations.get(target)
                if named is None:
                    raise Invalid("A local link has an unresolved named destination.")
                container[NameObject(key)] = named.dest_array


def target_fingerprint(doc, annotation, destinations):
    """Include the view parameters as well as the physical page."""
    container, key = local_target(annotation)
    if container is None or key not in container:
        return None, ()
    target = container[key]
    if isinstance(target, str):
        named = destinations.get(target)
        if named is None:
            return None, (str(target),)
        target = named.dest_array
    if not isinstance(target, list) or not target:
        return None, ()
    page = doc.get_page_number(target[0].get_object())
    return page, destination_view(target)


def destination_view(array):
    from pypdf.generic import NullObject

    return tuple(None if isinstance(v, NullObject) else str(v) for v in array[1:])


def outlines(doc, mapping=None):
    """Keep headings above retained children, even when their own page was removed."""

    def visit(items):
        result = []
        it = iter(items)
        entry = next(it, None)
        while entry is not None:
            following = next(it, None)
            children = []
            if isinstance(following, list):
                children = visit(following)
                following = next(it, None)
            target = doc.get_destination_page_number(entry)
            if mapping is not None:
                target = mapping.get(target)
            if mapping is None or target is not None or children:
                view = destination_view(entry.dest_array) if target is not None else ()
                result.append((entry.title, target, view, children))
            entry = following
        return result

    return visit(doc.outline)


def outline_count(tree):
    return sum(1 + outline_count(children) for _, _, _, children in tree)


def document_layers(doc, offset=0):
    """Identify groups by their source references. Display names need not be unique."""
    from pypdf.generic import IndirectObject

    root = doc.root_object
    if "/OCProperties" not in root:
        return [], {}
    properties = root["/OCProperties"]
    defaults = properties["/D"] if "/D" in properties else {}
    initial = defaults.get("/BaseState", "/ON")
    states = []
    refs = {}
    for ref in properties["/OCGs"]:
        if not isinstance(ref, IndirectObject) or ref in refs:
            raise Invalid("Invalid or repeated layer reference.")
        refs[ref] = offset + len(states)
        states.append([str(ref.get_object()["/Name"]), initial, False])
    for key in ("/ON", "/OFF", "/Locked"):
        if key in defaults:
            for ref in defaults[key]:
                if ref not in refs:
                    raise Invalid("Layer configuration refers to a missing group.")
                entry = states[refs[ref] - offset]
                if key == "/Locked":
                    entry[2] = True
                else:
                    entry[1] = key
    return states, refs


def page_layers(page, refs):
    """Bind direct marked-content resources to their group in the output catalog."""
    from pypdf.generic import IndirectObject

    resources = page["/Resources"] if "/Resources" in page else {}
    if "/Properties" not in resources:
        return {}
    return {
        key: refs[ref]
        for key, ref in resources["/Properties"].items()
        if isinstance(ref, IndirectObject) and ref in refs
    }


def copy_layers(writer, documents, states):
    """Clone after append so the catalog reuses the groups in each page's resources."""
    from pypdf.generic import ArrayObject, NameObject

    catalogs = [
        doc.root_object["/OCProperties"].clone(writer)
        for doc in documents
        if "/OCProperties" in doc.root_object
    ]
    if not catalogs:
        return
    target = catalogs[0]
    writer.root_object[NameObject("/OCProperties")] = target
    if len(catalogs) == 1:
        return
    if any(
        set(catalog) - {"/OCGs", "/D"} or "/D" not in catalog for catalog in catalogs
    ):
        raise Invalid("Cannot combine alternate or incomplete layer configurations.")
    if any(state not in ("/ON", "/OFF") for _, state, _ in states):
        raise Invalid("Cannot combine layers with undefined initial visibility.")
    arrays = ("/Order", "/Locked", "/RBGroups", "/AS")
    defaults = [catalog["/D"] for catalog in catalogs]

    def settings(config):
        return {
            k: config[k]
            for k in config
            if k not in (*arrays, "/BaseState", "/ON", "/OFF")
        }

    if any(settings(config) != settings(defaults[0]) for config in defaults[1:]):
        raise Invalid("Cannot combine differing document-wide layer settings.")
    groups = ArrayObject([group for props in catalogs for group in props["/OCGs"]])
    config = defaults[0]
    for key in arrays:
        if any(key in current for current in defaults):
            combined = ArrayObject()
            for current, props in zip(defaults, catalogs):
                if key in current:
                    combined.extend(current[key])
                elif key == "/Order":
                    combined.extend(props["/OCGs"])
            config[NameObject(key)] = combined
    target[NameObject("/OCGs")] = groups
    # Resolve each source's base state separately before combining their lists.
    config[NameObject("/BaseState")] = NameObject("/OFF")
    for key in ("/ON", "/OFF"):
        config[NameObject(key)] = ArrayObject(
            [
                ref
                for ref, (_, state, _) in zip(groups, states, strict=True)
                if state == key
            ]
        )


def inspect_document(data):
    doc = unencrypted_document(data)
    if doc is None:
        return {"encrypted": True, "page_operations_blocked_by": ["encryption"]}
    count = len(doc.pages)
    if not 1 <= count <= MAX_PAGES:
        return {
            "encrypted": False,
            "page_count": count,
            "page_operations_blocked_by": ["page_count"],
        }
    from privacy import inventory

    root = doc.root_object
    names = root["/Names"] if "/Names" in root else {}
    attachments = [a.name for a in doc.attachment_list]
    annotations = links = embedded = 0
    for page in doc.pages:
        for ref in page.annotations or []:
            kind = ref.get_object().get("/Subtype")
            annotations += 1
            links += kind == "/Link"
            embedded += kind == "/FileAttachment"
    blocked = restrictions(doc)
    layers, _ = document_layers(doc)
    properties = root["/OCProperties"] if "/OCProperties" in root else {}
    return {
        "encrypted": False,
        "page_count": count,
        "rotated_pages": sum(bool(p.rotation % 360) for p in doc.pages),
        "custom_page_labels": "/PageLabels" in root,
        "bookmarks": outline_count(outlines(doc)),
        "named_destinations": len(doc.named_destinations),
        "layers": len(layers),
        "hidden_layers": sum(state == "/OFF" for _, state, _ in layers),
        "alternate_layer_configs": len(properties["/Configs"])
        if "/Configs" in properties
        else 0,
        "annotations": annotations,
        "links": links,
        "document_attachments": len(attachments),
        "attachment_names": [a[:256] for a in attachments[:32]],
        "page_attachments": embedded,
        "metadata_keys": [key[:128] for key in sorted(metadata(doc))[:64]],
        "xmp_metadata": "/Metadata" in root,
        "privacy": inventory(doc),
        "has_form": "/AcroForm" in root,
        "has_signature_field": "signature" in blocked,
        "has_document_scripts": "/JavaScript" in names,
        "page_operations_blocked_by": blocked,
        "notice": "Checks structural indicators only. Signature validity is not evaluated. Page attachments travel with their page.",
    }


def coordinates(values):
    # FloatObject renders numbers at the writer's PDF precision. Compare those
    # exact decimal values so a harmless serialization round-trip is accepted.
    return tuple(Decimal(str(v.get_object())) for v in values)


def page_fingerprint(doc, page, destinations, layer_refs, mapping=None, turn=0):
    """Compare page content and retained annotation destinations after reopening."""
    digest = hashlib.sha256()
    if "/Contents" in page:
        from pypdf.generic import NullObject

        content = page["/Contents"]
        for stream in content if isinstance(content, list) else [content]:
            value = stream.get_object()
            if not isinstance(value, NullObject):
                contents = value.get_data()
                digest.update(len(contents).to_bytes(8, "big"))
                digest.update(contents)
    annotations = []
    for ref in page.annotations or []:
        annotation = ref.get_object()
        target, view = target_fingerprint(doc, annotation, destinations)
        if target is not None and mapping is not None:
            if target not in mapping:
                continue
            target = mapping[target]
        action = annotation["/A"] if "/A" in annotation else {}
        annotations.append(
            (
                annotation.get("/Subtype"),
                target,
                view,
                action.get("/S"),
                action.get("/URI"),
                annotation.get("/Contents"),
                coordinates(annotation["/Rect"]) if "/Rect" in annotation else (),
                coordinates(annotation["/QuadPoints"])
                if "/QuadPoints" in annotation
                else (),
                tuple(
                    coordinates(stroke.get_object())
                    for stroke in annotation["/InkList"]
                )
                if "/InkList" in annotation
                else (),
            )
        )
    return (
        digest.digest(),
        coordinates(page.mediabox),
        coordinates(page.cropbox),
        (page.rotation + turn) % 360,
        page_layers(page, layer_refs),
        annotations,
    )


def attachment_fingerprint(attachment, name, data):
    alternate = attachment.alternative_name
    if alternate == attachment.name:
        alternate = name
    return (
        name,
        hashlib.sha256(data).digest(),
        alternate,
        attachment.description,
        attachment.subtype,
        attachment.size,
        attachment.creation_date,
        attachment.modification_date,
        attachment.checksum,
        attachment.associated_file_relationship,
    )


def copy_attachment(writer, name, attachment, data):
    from pypdf.generic import TextStringObject

    copied = writer.add_attachment(name, data)
    alternate = attachment.alternative_name
    if alternate != attachment.name:
        copied.alternative_name = (
            TextStringObject(alternate) if alternate is not None else None
        )
    for key in (
        "description",
        "subtype",
        "size",
        "creation_date",
        "modification_date",
        "checksum",
    ):
        value = getattr(attachment, key)
        if value is not None:
            setattr(copied, key, value)
    if attachment.associated_file_relationship != "/Unspecified":
        copied.associated_file_relationship = attachment.associated_file_relationship


def xmp(doc):
    return (
        doc.root_object["/Metadata"].get_data()
        if "/Metadata" in doc.root_object
        else None
    )


@dataclass
class ExportPlan:
    pages: list = field(default_factory=list)
    layers: list = field(default_factory=list)
    bookmarks: list = field(default_factory=list)
    labels: list = field(default_factory=list)
    destinations: dict = field(default_factory=dict)
    attachments: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    @classmethod
    def original(cls, doc, *, retain_attachments=True):
        """The parts of a cloned document which a local edit must leave intact."""
        layers, refs = document_layers(doc)
        named = doc.named_destinations
        return cls(
            pages=[page_fingerprint(doc, p, named, refs) for p in doc.pages],
            layers=layers,
            bookmarks=outlines(doc),
            labels=doc.page_labels,
            destinations={
                k: (doc.get_destination_page_number(v), destination_view(v.dest_array))
                for k, v in named.items()
            },
            attachments=[
                attachment_fingerprint(a, a.name, a.content)
                for a in (doc.attachment_list if retain_attachments else ())
            ],
        )

    def verify(self, saved, info, xmp_data, *, overlays=None):
        if len(self.pages) != len(saved.pages):
            raise Invalid("Unexpected page count after export.")
        destinations = saved.named_destinations
        states, refs = document_layers(saved)
        if self.layers != states:
            raise Invalid("Export would change a layer or its initial visibility.")
        for index, (expected, page) in enumerate(zip(self.pages, saved.pages), start=1):
            if overlays and index in overlays:
                # Check the new stream, then compare the untouched original
                # streams with the same verifier as a normal cloned document.
                from pypdf.generic import ArrayObject, NameObject
                from copy import copy

                streams = page["/Contents"]
                if (
                    not isinstance(streams, list)
                    or not streams
                    or hashlib.sha256(streams[0].get_object().get_data()).digest()
                    != overlays[index]
                ):
                    raise Invalid("The saved OCR layer differs from the verified plan.")
                page = copy(page)
                page[NameObject("/Contents")] = ArrayObject(streams[1:])
            if page_fingerprint(saved, page, destinations, refs) != expected:
                raise Invalid(
                    f"Page {index} failed content, geometry or link verification."
                )
        if self.destinations != {
            name: (
                saved.get_destination_page_number(dest),
                destination_view(dest.dest_array),
            )
            for name, dest in destinations.items()
        }:
            raise Invalid("Export would change a retained named destination.")
        if self.bookmarks != outlines(saved):
            raise Invalid("Export would change a retained bookmark or its destination.")
        labels = self.labels or [str(i + 1) for i in range(len(self.pages))]
        if labels != saved.page_labels:
            raise Invalid("Export would change the printed page labels.")
        if info != metadata(saved) or xmp_data != xmp(saved):
            raise Invalid("Exported metadata differs from the planned metadata.")
        actual = [
            attachment_fingerprint(a, a.name, a.content) for a in saved.attachment_list
        ]
        if Counter(self.attachments) != Counter(actual):
            raise Invalid("Exported attachment names, attributes or contents changed.")
        return {
            "checks": [
                "page_count",
                "page_content",
                "page_boxes",
                "rotation",
                "layer_visibility",
                "annotations",
                "links",
                "bookmarks",
                "named_destinations",
                "metadata",
                "attachments",
                "page_labels",
            ],
            "bookmarks": outline_count(self.bookmarks),
            "layers": len(self.layers),
            "named_destinations": len(self.destinations),
            "document_attachments": len(actual),
            "warnings": self.warnings,
        }


def _layout(name, args, documents):
    """Group imports by source. The first instance owns incoming destinations."""
    layout = []
    selected = {n: {} for n in range(1, len(documents) + 1)}
    if name == "organize":
        for item in args["pages"]:
            if item["kind"] == "blank":
                layout.append(item)
                continue
            source, page = item["source"], item["page"]
            if source not in selected or page > len(documents[source - 1].pages):
                raise Invalid("A page in the plan is outside its source PDF.")
            selected[source].setdefault(page - 1, len(layout))
            layout.append(item)
        if not all(selected.values()):
            raise Invalid("Remove unused sources from the page plan.")
    else:
        for number, doc in enumerate(documents, start=1):
            pages = args.get("pages", [])
            if len(set(pages)) != len(pages) or any(p > len(doc.pages) for p in pages):
                raise Invalid("Select distinct physical pages within the source PDF.")
            selection = pages if name == "split" else range(1, len(doc.pages) + 1)
            if len(layout) + len(selection) > MAX_PAGES:
                raise Invalid("Output exceeds 2000 pages.")
            turns = set(pages) if name == "rotate" else set()
            for page in selection:
                selected[number][page - 1] = len(layout)
                layout.append(
                    dict(
                        kind="page",
                        source=number,
                        page=page,
                        rotation=args["degrees"]
                        if name == "rotate" and (not turns or page in turns)
                        else 0,
                    )
                )
    return layout, selected


def _duplicate(writer, page):
    """Share immutable page resources, but give each instance its own annotations."""
    from pypdf import PageObject
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject

    copy = PageObject(pdf=writer)
    copy.update(page)
    copy.pop("/Parent", None)
    copy.pop("/Annots", None)
    ref = writer._add_object(copy)
    if page.annotations:
        entries = ArrayObject()
        links = {}
        for annotation in page.annotations:
            value = DictionaryObject(annotation.get_object())
            if "/P" in value:
                value[NameObject("/P")] = ref
            duplicate = writer._add_object(value)
            links[id(annotation.get_object())] = duplicate
            entries.append(duplicate)
        for annotation in entries:
            item = annotation.get_object()
            for key in ("/Popup", "/Parent", "/IRT"):
                if key in item and id(item[key]) in links:
                    item[NameObject(key)] = links[id(item[key])]
        copy[NameObject("/Annots")] = entries
    return copy


def _arrange(writer, layout, imports, plan):
    """Reorder original page references so links, outlines and names stay valid."""
    from pypdf.generic import ArrayObject, NameObject, NumberObject

    root = writer.root_object["/Pages"]
    pages = []
    used = set()
    for index, entry in enumerate(layout):
        if entry["kind"] == "blank":
            page = writer.add_blank_page(width=entry["width"], height=entry["height"])
            plan.pages[index] = page_fingerprint(writer, page, {}, {})
        else:
            key = (entry["source"], entry["page"] - 1)
            page = imports[key]
            if key in used:
                page = _duplicate(writer, page)
            used.add(key)
        pages.append(page)
    # Apply rotations only after making every duplicate, otherwise a turn on
    # the first instance would change the starting rotation of later copies.
    for page, entry in zip(pages, layout, strict=True):
        page[NameObject("/Parent")] = root.indirect_reference
        if entry.get("rotation"):
            page.rotation = (page.rotation + entry["rotation"]) % 360
    root[NameObject("/Kids")] = ArrayObject([page.indirect_reference for page in pages])
    root[NameObject("/Count")] = NumberObject(len(pages))
    writer.flattened_pages = pages
    duplicates = (
        len(pages) - len(used) - sum(entry["kind"] == "blank" for entry in layout)
    )
    if duplicates:
        plan.warnings.append(
            f"Added {duplicates} duplicate pages. Incoming links and bookmarks target the first instance."
        )


def compose(name, args, sources, output):
    from pypdf import PdfWriter
    from pypdf.generic import NameObject, TextStringObject

    documents = [reader(data) for data, _ in sources]
    plan = ExportPlan()
    writer = PdfWriter()
    writer.pdf_header = max(writer.pdf_header, *(doc.pdf_header for doc in documents))
    rotate = name == "rotate"
    info = metadata(documents[0])
    xmp_data = xmp(documents[0])
    custom_labels = any("/PageLabels" in doc.root_object for doc in documents)
    layout, selections = _layout(name, args, documents)
    imports = {}
    plan.pages = [None] * len(layout)
    if custom_labels:
        plan.labels = [str(i + 1) for i in range(len(layout))]
    attachment_bytes = 0
    used_names = set()
    for number, doc in enumerate(documents, start=1):
        blocked = restrictions(doc)
        if blocked:
            raise Invalid(
                f"Source {number} cannot be rewritten safely ({', '.join(blocked)})."
            )
        mapping = selections[number]
        selection = list(mapping)
        states, layer_refs = document_layers(doc, len(plan.layers))
        plan.layers.extend(states)
        if states and len(selection) < len(doc.pages):
            plan.warnings.append(
                f"Source {number}: document layer names are retained even for a page subset."
            )
        destinations = doc.named_destinations
        if not rotate:
            resolve_named_links(doc, selection, destinations)
        source_labels = doc.page_labels if "/PageLabels" in doc.root_object else None
        dropped_links = 0
        fingerprints = {}
        for position, entry in enumerate(layout):
            if entry.get("source") != number:
                continue
            index = entry["page"] - 1
            page = doc.pages[index]
            key = (index, entry["rotation"])
            if key not in fingerprints:
                fingerprints[key] = page_fingerprint(
                    doc, page, destinations, layer_refs, mapping, entry["rotation"]
                )
            expected = plan.pages[position] = fingerprints[key]
            dropped_links += len(page.annotations or []) - len(expected[-1])
            if source_labels:
                plan.labels[position] = source_labels[index]
        if dropped_links:
            plan.warnings.append(
                f"Source {number}: omitted {dropped_links} links to excluded pages."
            )
        tree = outlines(doc, None if rotate else mapping)
        plan.bookmarks.extend(tree)
        if not rotate:
            removed = outline_count(outlines(doc)) - outline_count(tree)
            if removed:
                plan.warnings.append(
                    f"Source {number}: omitted {removed} bookmarks without retained targets."
                )
            if any(
                key in doc.root_object
                for key in ("/StructTreeRoot", "/Collection", "/AF", "/OpenAction")
            ):
                plan.warnings.append(
                    f"Source {number}: document structure tags, portfolio, associations or opening actions may be omitted."
                )
        if rotate:
            writer.clone_document_from_reader(doc)
            for page, entry in zip(writer.pages, layout, strict=True):
                if entry["rotation"]:
                    page.rotation = (page.rotation + entry["rotation"]) % 360
        else:
            start = len(writer.pages)
            writer.append(doc, pages=selection, import_outline=True)
            for i, original in enumerate(selection):
                imports[(number, original)] = writer.pages[start + i]
            other = metadata(doc)
            shared = {k: v for k, v in info.items() if other.get(k) == v}
            if shared != info or shared != other:
                plan.warnings.append(
                    f"Source {number}: only common document metadata was retained."
                )
            info = shared
            if xmp_data != xmp(doc):
                plan.warnings.append(
                    f"Source {number}: differing XMP metadata was omitted."
                )
                xmp_data = None
        renamed = excluded = 0
        for title, dest in destinations.items():
            target = doc.get_destination_page_number(dest)
            if not rotate and target not in mapping:
                excluded += 1
                continue
            original_target = target
            target = mapping.get(target)
            key = title
            # append() keeps the first destination with each name. Preserve the
            # others under unique names and keep local links bound to their source.
            if key in plan.destinations:
                suffix = 2
                while key in plan.destinations or key in destinations:
                    key = f"{title} ({suffix})"
                    suffix += 1
                array = dest.dest_array
                array[0] = imports[number, original_target].indirect_reference
                writer.add_named_destination_array(TextStringObject(key), array)
                renamed += 1
            plan.destinations[key] = (target, destination_view(dest.dest_array))
        if excluded:
            plan.warnings.append(
                f"Source {number}: omitted {excluded} named destinations outside the selection."
            )
        if renamed:
            plan.warnings.append(
                f"Source {number}: numbered {renamed} duplicate named destinations."
            )
        omitted = 0
        duplicates = 0
        for attachment in doc.attachment_list:
            if not rotate and args["attachments"] == "omit":
                omitted += 1
                continue
            data = attachment.content
            attachment_bytes += len(data)
            if attachment_bytes > MAX_BYTES:
                raise Invalid("Embedded files exceed the 64 MiB verification limit.")
            filename = attachment.name
            if not rotate:
                original = PurePath(filename)
                suffix = 2
                while filename in used_names:
                    filename = f"{original.stem} ({suffix}){original.suffix}"
                    suffix += 1
                if filename != attachment.name:
                    duplicates += 1
                used_names.add(filename)
                copy_attachment(writer, filename, attachment, data)
            plan.attachments.append(attachment_fingerprint(attachment, filename, data))
        if omitted:
            plan.warnings.append(
                f"Source {number}: omitted {omitted} document attachments as requested."
            )
        if duplicates:
            plan.warnings.append(
                f"Source {number}: numbered {duplicates} duplicate attachment names."
            )

    if not rotate:
        copy_layers(writer, documents, plan.layers)
        if name == "organize":
            _arrange(writer, layout, imports, plan)
        writer.metadata = info or None
        if xmp_data is not None:
            writer.root_object[NameObject("/Metadata")] = (
                documents[0].root_object["/Metadata"].clone(writer)
            )
        for index, label in enumerate(plan.labels):
            writer.set_page_label(index, index, prefix=label)
    writer.write(output)
    verification = plan.verify(reader(output.getvalue()), info, xmp_data)
    return len(plan.pages), verification
