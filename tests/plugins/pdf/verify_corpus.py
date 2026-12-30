"""Compare page exports with a local corpus using the real Ash PDFium worker."""

import argparse
from collections import Counter
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from PIL import Image
from pypdf import PdfWriter
from pypdf.errors import PdfReadError

ROOT = Path(__file__).resolve().parents[3]


def require(check, message):
    if not check:
        raise AssertionError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sample(worker, data, pages, stats, search=False):
    """Use only private temporary copies. Never include page text in reports."""
    with tempfile.TemporaryDirectory(prefix="ash-pdf-sample-") as directory:
        root = Path(directory)
        pdf = root / "source.pdf"
        pdf.write_bytes(data)
        sha = digest(data)

        def request(operation, items):
            commands = [
                json.dumps(
                    dict(
                        source=str(pdf), source_sha256=sha, operation={operation: item}
                    )
                )
                for item in items
            ]
            proc = subprocess.run(
                [worker, "--pdf-worker-protocol=2"],
                input=("\n".join(commands) + "\n").encode(),
                capture_output=True,
                timeout=30,
                check=True,
            )
            replies = [json.loads(row) for row in proc.stdout.splitlines()]
            require(len(replies) == len(items), "Incomplete PDFium response")
            results = []
            for reply in replies:
                require("Ok" in reply, "PDFium refused page operation")
                result = reply["Ok"][operation]
                require(result["sha256"] == sha, "Unexpected source revision")
                results.append(result)
            return results

        def path(page):
            return root / f"{page}.png"

        rendered = request(
            "Page",
            [
                dict(
                    image=str(path(number)),
                    modified=None,
                    page=number,
                    dimension=640,
                    area="Page",
                    output="Image",
                    edit=None,
                )
                for number in pages
            ],
        )
        samples = {}
        terms = []
        for number, page in zip(pages, rendered, strict=True):
            require(page["page"] == number, "Unexpected physical page")
            png = path(number).read_bytes()
            require(digest(png) == page["imageSha256"], "Incorrect raster digest")
            samples[number] = png, digest(page["text"].encode())
            if search and (term := re.search(r"[^\W_]{3,24}", page["text"])):
                terms.append((number, term[0], page["text"].encode("utf-16-le")))
        if terms:
            replies = request(
                "Search",
                [
                    dict(
                        query=term,
                        matchCase=True,
                        wholeWord=False,
                        isRegex=False,
                        cursor=dict(page=number, offset=0),
                    )
                    for number, term, _ in terms
                ],
            )
            for (number, term, raw), reply in zip(terms, replies, strict=True):
                matches = [
                    m
                    for m in reply["matches"]
                    if m["page"] == number
                    and raw[m["start"] * 2 : m["end"] * 2] == term.encode("utf-16-le")
                ]
                require(matches, "Search did not return the original UTF-16 span")
                stats["text_probes"] += 1
                stats["located_probes"] += int(any(m["bounds"] for m in matches))
        return samples


def rotation_reference(worker, data, stats):
    # Changing only /Rotate in an incremental update keeps every source byte
    # intact and exercises PDFium with the same font hinting and image sampling.
    writer = PdfWriter(io.BytesIO(data), incremental=True)
    writer.pages[0].rotate(90)
    expected = io.BytesIO()
    writer.write(expected)
    require(expected.getvalue().startswith(data), "Expected an incremental update")
    return sample(worker, expected.getvalue(), [1], stats)[1]


def check_form(data, stats):
    import forms

    fields = forms.fields(data, digest(data), 0)
    changes = []
    for field in fields["fields"]:
        if field["reason"]:
            continue
        if field["kind"] == "text":
            value = "Ash"[: field["max_length"]]
        else:
            value = next(
                (v["value"] for v in field["options"] if v["value"] != "/Off"), None
            )
        if value:
            changes.append(dict(name=field["name"], value=value))
    if not changes:
        stats["forms_review_only"] += 1
        return "review only"
    output = io.BytesIO()
    _, report = forms.fill(data, changes, output)
    require(not report["skipped_fields"], "Skipped editable fields")
    copy = output.getvalue()
    items = {
        f["name"]: f["value"] for f in forms.fields(copy, digest(copy), 0)["fields"]
    }
    require(
        all(items[c["name"]] == c["value"] for c in changes), "Incorrect saved widget"
    )
    stats["form_copies"] += 1
    stats["filled_fields"] += len(changes)
    return "verified"


def check_preparation(worker, data, stats, meta):
    """Check all-page writes against the saved source and a separate PDFium process."""
    import files
    import preparation
    import structure

    count = meta["page_count"]
    selected = sorted({1, count})
    categories = ["metadata", "attachments", "actions", "annotations", "links"]
    result = {}
    for name, options in (
        ("compress", dict(target_bytes=max(1, len(data) * 3 // 4), allow_lossy=True)),
        ("crop", dict(pages=[], bounds=None, padding=6)),
        (
            "redact",
            dict(
                regions=[
                    dict(page=n, bounds=dict(x=0.2, y=0.25, width=0.5, height=0.4))
                    for n in selected
                ]
            ),
        ),
        ("sanitize", dict(remove=categories)),
    ):
        out = files.LimitedOutput()
        pages, report = preparation.prepare(name, (data, digest(data)), options, out)
        require(count == pages, "Unexpected count")
        saved = out.getvalue()
        exported = structure.inspect_document(saved)
        require(exported["page_count"] == count, "Incorrect copy count")
        sampled = sample(worker, saved, selected, stats)
        if name == "compress":
            proof = report["compression"]
            require(
                proof["output_bytes"] == len(saved) <= len(data),
                "Compression increased size",
            )
            require(proof["unchanged"] == (data == saved), "Incorrect savings status")
            require(
                proof["target_met"] == (len(saved) <= options["target_bytes"]),
                "Incorrect target status",
            )
            stats["smaller_copies"] += int(len(saved) < len(data))
            stats["targets_met"] += int(proof["target_met"])
            stats["input_bytes"] += len(data)
            stats["compressed_bytes"] += len(saved)
        elif name == "crop":
            proof = report["crop"]
            require(proof["selected"] == count, "Incomplete batch crop")
            stats["pages_checked_for_crop"] += count
            stats["pages_cropped"] += proof["changed"]
            stats["blank_pages_skipped"] += len(proof["blank"])
        elif name == "redact":
            proof = report["redaction"]
            require(
                not any(exported["privacy"].values()), "Unexpected redacted structure"
            )
            require(proof["pages"] == selected, "Redaction page mismatch")
            for raster, text in sampled.values():
                require(text == digest(b""), "Redacted page still has text")
                with Image.open(io.BytesIO(raster)) as image:
                    w, h = image.size
                    region = image.crop(
                        (
                            round(0.25 * w),
                            round(0.3 * h),
                            round(0.65 * w),
                            round(0.6 * h),
                        )
                    )
                    require(
                        region.convert("RGB").getbbox() is None,
                        "Marked pixels were not black",
                    )
                stats["verified_masks"] += 1
            stats["rebuilt_pages"] += count
        else:
            proof = report["cleanup"]
            require(
                proof["before"] == meta["privacy"],
                "Inconsistent inventory before cleanup",
            )
            require(
                proof["after"] == exported["privacy"]
                and not any(proof["after"].values()),
                "Retained private structures",
            )
            stats["cleaned_indicators"] += sum(proof["before"].values())
        result[name] = proof
        stats["reopened_preparation_exports"] += 1
    return result


def check_file(structure, worker, data, stats):
    import comparison

    try:
        meta = structure.inspect_document(data)
    except PdfReadError:
        stats["unreadable"] += 1
        return {"inspect": "rejected PdfReadError"}
    if blocked := meta["page_operations_blocked_by"]:
        try:
            structure.compose(
                "rotate", dict(degrees=90, pages=[1]), [(data, None)], io.BytesIO()
            )
        except structure.Invalid:
            stats["protected"] += 1
            result = {"inspect": "block", "blocked": blocked, "refusal": "ok"}
            if meta.get("has_form"):
                result["form"] = check_form(data, stats)
            return result
        raise AssertionError("Restricted document was rewritten")

    count = meta["page_count"]
    selection = [count, 1] if count > 1 else [1]
    result = {"inspect": "ok", "pages": count}
    probe_counts = Counter()
    original = sample(worker, data, selection, probe_counts, search=True)
    stats.update(probe_counts)
    result["sampled_pages"] = selection
    result["text_probes"] = probe_counts["text_probes"]
    result["located_probes"] = probe_counts["located_probes"]
    stats["source_pages_sampled"] += len(selection)

    def physical(source, page):
        return dict(kind="page", source=source, page=page, rotation=0)

    plan = [physical(1, page) for page in range(1, count + 1)]
    plan.extend(
        [dict(kind="blank", width=420, height=595), physical(2, count), physical(1, 1)]
    )
    for name, args, copies, expected, mapping in (
        ("rotate", dict(pages=[1], degrees=90), 1, count, {1: 1}),
        (
            "organize",
            dict(pages=plan, attachments="preserve"),
            2,
            count + 3,
            {1: 1, count + 2: count, count + 3: 1},
        ),
        (
            "split",
            dict(pages=selection, attachments="preserve"),
            1,
            len(selection),
            dict(enumerate(selection, 1)),
        ),
        (
            "merge",
            dict(attachments="preserve"),
            2,
            count * 2,
            {p + offset: p for offset in (0, count) for p in selection},
        ),
    ):
        out = io.BytesIO()
        size, report = structure.compose(name, args, [(data, None)] * copies, out)
        require(size == expected, f"Incorrect page count for {name}")
        result[name] = "ok"
        if report["warnings"]:
            result[name + "_warnings"] = len(report["warnings"])
        stats["reopened_exports"] += 1
        if name == "organize":
            copy = out.getvalue()
            pair = comparison.compare([(data, digest(data)), (copy, digest(copy))], 0)
            require(
                pair["unchanged"] == count
                and pair["added"] == 3
                and pair["changed"] == 0,
                "Page alignment or visible content differs",
            )
            stats["verified_comparisons"] += 1
            stats["aligned_unchanged_pages"] += count
            result["comparison"] = "verified"
        actual = sample(worker, out.getvalue(), list(mapping), stats)
        for dest, src in mapping.items():
            if name != "rotate":
                require(
                    original[src][0] == actual[dest][0],
                    f"{name} changed page {src} pixels",
                )
                require(
                    original[src][1] == actual[dest][1],
                    f"{name} changed page {src} text",
                )
                stats["matching_images_and_text"] += 1
                continue
            with (
                Image.open(io.BytesIO(original[src][0])) as image,
                Image.open(io.BytesIO(actual[dest][0])) as turned,
            ):
                require(
                    image.size[::-1] == turned.size, "Rotation did not swap dimensions"
                )
            require(
                actual[dest] == rotation_reference(worker, data, stats),
                "Rotation differs from an incremental change to the first page",
            )
            stats["quarter_turns"] += 1
        result["native_" + name] = "ok"
    result["preparation"] = check_preparation(worker, data, stats, meta)
    stats["rewritable"] += 1
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    worker = os.environ.get("ASH_TEST_PDF_WORKER")
    if not worker or not Path(worker).is_absolute() or not Path(worker).is_file():
        parser.error(
            "Set ASH_TEST_PDF_WORKER to the absolute path of the native worker"
        )
    files = sorted(args.corpus.glob("*.pdf"))
    if not files or (args.report and args.report.suffix.lower() != ".json"):
        parser.error(
            "Provide a directory with PDF samples and an optional JSON report path"
        )

    sys.dont_write_bytecode = True
    os.environ["ASH_FILE_RUNTIME"] = worker
    sys.path.insert(0, str(ROOT / "src/plugins/pdf/0.5.0/server"))
    import structure

    stats = Counter()
    cases = {}
    for path in files:
        data = path.read_bytes()
        try:
            cases[path.name] = check_file(structure, worker, data, stats)
        except Exception as error:
            error.add_note(f"Corpus sample: {path.name}")
            raise
        require(path.read_bytes() == data, "Corpus changed during verification")
    print(json.dumps(stats, sort_keys=True))
    if args.report:
        args.report.write_text(json.dumps(cases, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
