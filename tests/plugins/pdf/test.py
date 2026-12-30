"""Exercise the packaged file tools with independent snapshots over MCP stdio."""

import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

VERSION = sys.argv.pop(1)
ROOT = Path(__file__).resolve().parents[3] / "src/plugins/pdf" / VERSION
SERVERS = json.loads((ROOT / "plugin.json").read_bytes())["extensions"][
    "io.github.chogng.ash"
]["servers"]
HAS_INSPECT = "inspect" in SERVERS.get("pdf-files", {}).get("tools", [])
HAS_WORKFLOWS = "organize" in SERVERS.get("pdf-files", {}).get("tools", [])
HAS_PREPARATION = "redact" in SERVERS.get("pdf-files", {}).get("tools", [])
PREPARE = unittest.skipUnless(
    HAS_PREPARATION and os.environ.get("ASH_TEST_PDF_WORKER"),
    "Requires PDF preparation and the native worker",
)
READ_TOOLS = {"extract_tables", "inspect", "compare", "form_fields"}
ROWS = [["名称", "Qty", "Cost"], ["苹果", "2", ""], ["Pear", "5", "4.50"]]


def rotated_scan():
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import RectangleObject

    source = PdfReader(Path(__file__).with_name("scan.pdf"))
    writer = PdfWriter()
    # Compensate for the page rotation so the same scan is upright in every view.
    for angle, transform in (
        (0, (1, 0, 0, 1, 30, 35)),
        (90, (0, 1, -1, 0, 270, 35)),
        (180, (-1, 0, 0, -1, 590, 275)),
        (270, (0, -1, 1, 0, 30, 595)),
    ):
        writer.reset_translation(source)
        target = writer.add_page(source.pages[0])
        target.add_transformation(transform)
        width, height = (240, 560) if angle % 180 else (560, 240)
        target.mediabox = RectangleObject([0, 0, width + 60, height + 70])
        target.cropbox = RectangleObject([30, 35, width + 30, height + 35])
        target.rotation = angle
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


@unittest.skipIf(VERSION == "0.1.0", "Before the PDF file creation server")
class PdfTest(unittest.TestCase):
    def setUp(self):
        self.work = self.enterContext(
            tempfile.TemporaryDirectory(prefix="ash-pdf-plugin-test-")
        )
        self.process = subprocess.Popen(
            [sys.executable, "-IB", ROOT / "server/files.py"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env={
                **os.environ,
                "ASH_FILE_RUNTIME": os.environ.get("ASH_TEST_PDF_WORKER", ""),
                "TEMP": self.work,
                "TMP": self.work,
                "TMPDIR": self.work,
            },
        )
        self.addCleanup(self.stop)
        self.assertEqual(self.rpc("initialize", {})["serverInfo"]["version"], VERSION)

    def stop(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
            raise
        finally:
            self.process.stdout.close()

    def rpc(self, method, params):
        self.process.stdin.write(
            (
                json.dumps(dict(id=1, jsonrpc="2.0", method=method, params=params))
                + "\n"
            ).encode()
        )
        self.process.stdin.flush()
        return json.loads(self.process.stdout.readline())["result"]

    def call(self, name, files=(), *, error=False, old=False, existing=False, **kwargs):
        with tempfile.TemporaryDirectory(prefix="ash-file-tool-") as tmp:
            root = Path(tmp)
            read = name in READ_TOOLS
            args = dict(kwargs)
            if read:
                path = root / "input"
                path.write_bytes(files[0])
                args.update(path=str(path), expected_sha256="0" * 64 if old else None)
                if name == "compare":
                    args["expected_sha256"] = hashlib.sha256(files[0]).hexdigest()
                    second = root / "input-0"
                    second.write_bytes(files[1])
                    args["source_files"] = [
                        dict(
                            path=str(second),
                            expected_sha256="0" * 64
                            if old
                            else hashlib.sha256(files[1]).hexdigest(),
                        )
                    ]
            else:
                path = root / "output"
                if existing:
                    path.write_bytes(b"keep")
                args.update(path=str(path), source_files=[])
                if HAS_INSPECT and name in ("merge", "split"):
                    args.setdefault("attachments", "preserve")
                for index, data in enumerate(files):
                    src = root / f"input-{index}"
                    src.write_bytes(data)
                    args["source_files"].append(
                        dict(
                            path=str(src),
                            expected_sha256="0" * 64
                            if old
                            else hashlib.sha256(data).hexdigest(),
                        )
                    )
            result = self.rpc(
                "tools/call",
                dict(
                    name=name,
                    arguments=args,
                    _meta={
                        "ash/file": dict(
                            version=3 if name == "compare" else 1 if read else 2,
                            output=None if read else str(path),
                        )
                    },
                ),
            )
            for index, data in enumerate(files):
                self.assertEqual(
                    (
                        root
                        / (
                            "input"
                            if read and not index
                            else f"input-{index - int(read)}"
                        )
                    ).read_bytes(),
                    data,
                )
            if error:
                self.assertTrue(result["isError"], result)
                if existing:
                    self.assertEqual(path.read_bytes(), b"keep")
                elif not read:
                    self.assertFalse(path.exists())
                return
            self.assertFalse(result["isError"], result)
            meta = json.loads(result["content"][0]["text"])
            data = path.read_bytes()
            self.assertEqual(meta["sha256"], hashlib.sha256(data).hexdigest())
            self.last_result = meta
            return meta if read else data

    def sample(self):
        return self.call(
            "create",
            title="季度报告",
            paper="A4",
            blocks=[
                dict(kind="table", rows=ROWS),
                dict(kind="page_break"),
                dict(kind="heading", text="Second"),
                dict(kind="paragraph", text="<img src='never'/> & 中文"),
            ],
        )

    def check_external_readers(self, source, saved, pages, fields=(), edits=None):
        """Optional independent readers for the two synthetic export fixtures."""
        if not os.environ.get("ASH_TEST_PDFJS"):
            return
        from PIL import Image, ImageChops

        root = Path(self.work)
        for name, data in (("source", source), ("copy", saved)):
            path = root / f"{name}.pdf"
            path.write_bytes(data)
            subprocess.run(
                ["pdftoppm", "-cropbox", "-r", "144", "-png", path, root / name],
                check=True,
                timeout=30,
                capture_output=True,
            )
        subprocess.run(
            ["node", Path(__file__).with_name("interop.mjs"), root / "copy.pdf"],
            input=json.dumps(dict(pages=pages, edits=edits)).encode(),
            check=True,
            timeout=45,
        )
        for page in range(1, pages + 1):
            with (
                Image.open(root / f"source-{page}.png") as original,
                Image.open(root / f"copy-{page}.png") as copy,
            ):
                self.assertEqual(original.size, copy.size)
                delta = ImageChops.difference(
                    original.convert("RGB"), copy.convert("RGB")
                )
                # Every changed form widget must render differently. Allow two
                # pixels of antialiasing around its edges. An OCR copy must match
                # at every pixel, with no exclusions.
                for field in fields:
                    for location in field["locations"]:
                        if location["page"] != page:
                            continue
                        box = location["bounds"]
                        left = round(box["x"] * original.width)
                        top = round(box["y"] * original.height)
                        right = round((box["x"] + box["width"]) * original.width)
                        bottom = round((box["y"] + box["height"]) * original.height)
                        visible = delta.crop((left, top, right, bottom)).getbbox()
                        self.assertEqual(
                            visible is not None, field["name"] in edits, field["name"]
                        )
                        if visible:
                            delta.paste(
                                (0, 0, 0), (left - 2, top - 2, right + 2, bottom + 2)
                            )
                self.assertIsNone(delta.getbbox(), f"Unexpected changes on page {page}")

    @unittest.skipUnless(HAS_WORKFLOWS, "Before visual page planning")
    def test_organize_interleaved_duplicates_bookmarks_links_and_blanks(self):
        from pypdf import PdfReader, PdfWriter
        from pypdf.annotations import Link, Text

        def source(width):
            writer = PdfWriter()
            for index in range(3):
                writer.add_blank_page(width=width + index, height=900)
            writer.add_outline_item(title="Front", page_number=0)
            writer.add_outline_item(title="Third", page_number=2)
            writer.add_named_destination("Third", 2)
            writer.add_annotation(0, Link(rect=(0, 0, 11, 11), target_page_index=2))
            writer.add_annotation(0, Text(rect=(5, 5, 22, 22), text="note"))
            writer.add_attachment("report.txt", b"keep")
            writer.set_page_label(0, 1, style="/r")
            out = io.BytesIO()
            writer.write(out)
            return out.getvalue()

        def page(s, n, r=0):
            return dict(kind="page", source=s, page=n, rotation=r)

        sources = [source(400), source(600)]
        pages = [
            page(1, 3, 90),
            page(2, 1, 270),
            page(1, 1),
            dict(kind="blank", width=555, height=777),
            page(2, 3),
            page(1, 3),
            page(2, 1, 90),
        ]
        for mode in ["preserve", "omit"]:
            data = self.call("organize", sources, pages=pages, attachments=mode)
            saved = PdfReader(io.BytesIO(data))
            self.assertEqual(
                [(p.mediabox.width, p.rotation) for p in saved.pages],
                [
                    (402, 90),
                    (600, 270),
                    (400, 0),
                    (555, 0),
                    (602, 0),
                    (402, 0),
                    (600, 90),
                ],
            )
            self.assertEqual(len(saved.attachments), 2 if mode == "preserve" else 0)
            self.assertEqual(len(saved.outline), 4)
            self.assertEqual(
                sorted(
                    saved.get_destination_page_number(v)
                    for v in saved.named_destinations.values()
                ),
                [0, 4],
            )
            first = saved.pages[1].annotations
            repeated = saved.pages[6].annotations
            self.assertNotEqual(first[0], repeated[0])
            for row in (first, repeated):
                self.assertEqual(
                    row[0].get_object()["/Dest"][0], saved.pages[4].indirect_reference
                )
                self.assertEqual(row[1].get_object()["/Contents"], "note")
            self.assertEqual(saved.pages[3].mediabox.height, 777)
        for bad in [
            [],
            [page(1, 1)],
            [page(1, 4), page(2, 2)],
            [page(3, 1)],
            [page(1, 1, 45), page(2, 1)],
            [dict(kind="blank", width=0, height=100)],
        ]:
            self.call("organize", sources, pages=bad, attachments="omit", error=True)
        self.call(
            "organize",
            sources,
            pages=pages,
            attachments="omit",
            error=True,
            existing=True,
        )
        self.call(
            "organize", sources, pages=pages, attachments="omit", error=True, old=True
        )

    def form_sample(self):
        from reportlab.pdfgen.canvas import Canvas

        buf = io.BytesIO()
        canvas = Canvas(buf, pagesize=(400, 700), invariant=1)
        form = canvas.acroForm
        form.textfield(
            name="name",
            tooltip="Full name",
            x=20,
            y=620,
            width=240,
            height=18,
            maxlen=32,
            fieldFlags="required",
        )
        form.textfield(name="fixed", x=20, y=550, value="seed", fieldFlags="readOnly")
        form.checkbox(name="agree", x=20, y=470, checked=False)
        form.radio(name="method", value="mail", selected=True, x=20, y=420)
        form.radio(name="method", value="phone", selected=False, x=100, y=420)
        form.choice(
            name="city",
            options=[("New York", "NY"), ("Berlin", "BER")],
            value="NY",
            x=20,
            y=320,
        )
        form.textfield(
            name="notes", x=20, y=180, width=240, height=80, fieldFlags="multiline"
        )
        form.textfield(
            name="password", x=20, y=80, value="PRIVATE", fieldFlags="password"
        )
        canvas.showPage()
        canvas.save()
        return buf.getvalue()

    @unittest.skipUnless(HAS_WORKFLOWS, "Before form filling")
    def test_fill_and_reopen_widgets_export_values_and_restrictions(self):
        from pypdf import PdfReader, PdfWriter
        from pypdf.generic import NameObject, DictionaryObject, NumberObject

        data = self.form_sample()
        before = self.call("form_fields", [data], offset=0)
        self.assertNotIn("PRIVATE", json.dumps(before))
        self.assertEqual(before["field_count"], 7)
        self.assertIsNone(before["next_offset"])
        self.assertEqual(before["fields"][0]["label"], "Full name")
        self.assertTrue(before["fields"][0]["required"])
        self.assertEqual(before["fields"][1]["reason"], "read_only")
        self.assertEqual(before["fields"][-1]["reason"], "special_text")
        self.assertEqual(len(before["fields"][3]["locations"]), 2)
        self.assertIn(
            "#page=1&sha256=", before["fields"][3]["locations"][1]["citation"]
        )
        edits = dict(
            name="Ash \u6587\u6863",
            agree="/Yes",
            method="/phone",
            city="BER",
            notes="a\nb",
        )
        values = [
            dict(name=k, value=v)
            for k, v in dict(**edits, fixed="no", missing="no").items()
        ]
        saved = self.call("fill_form", [data], fields=values)
        self.check_external_readers(data, saved, 1, before["fields"], edits)
        verification = self.last_result["verification"]
        self.assertEqual(verification["filled_fields"], list(edits))
        self.assertEqual(
            [x["reason"] for x in verification["skipped_fields"]],
            ["read_only", "not_found"],
        )
        result = self.call("form_fields", [saved], offset=0)
        actual = {f["name"]: f["value"] for f in result["fields"]}
        self.assertEqual(actual, {**edits, "fixed": "seed", "password": ""})
        doc = PdfReader(io.BytesIO(saved))
        self.assertFalse(doc.root_object["/AcroForm"]["/NeedAppearances"].value)
        widgets = [w.get_object() for w in doc.pages[0].annotations]
        self.assertEqual([w["/AS"] for w in widgets[2:5]], ["/Yes", "/Off", "/phone"])
        self.assertIn(b"BT", widgets[0]["/AP"]["/N"].get_data())
        for changes in [
            [],
            [values[0]] * 2,
            [dict(name="name", value="")],
            [dict(name="name", value="x" * 33)],
            [dict(name="method", value="phone")],
            [dict(name="city", value="Berlin")],
            [dict(name="password", value="field")],
        ]:
            self.call("fill_form", [data], fields=changes, error=True)
        self.call("fill_form", [data], fields=values, error=True, existing=True)
        self.call("fill_form", [data], fields=values, error=True, old=True)
        self.call(
            "organize",
            [data],
            pages=[dict(kind="page", source=1, page=1, rotation=90)],
            attachments="omit",
            error=True,
        )
        for key, block in [
            ("/Perms", "permissions"),
            ("/XFA", "xfa"),
            ("/SigFlags", "signature"),
        ]:
            writer = PdfWriter(clone_from=io.BytesIO(data))
            target = (
                writer.root_object
                if key == "/Perms"
                else writer.root_object["/AcroForm"]
            )
            target[NameObject(key)] = (
                NumberObject(3) if key == "/SigFlags" else DictionaryObject()
            )
            output = io.BytesIO()
            writer.write(output)
            self.assertIn(
                block,
                self.call("form_fields", [output.getvalue()], offset=0)["blocked_by"],
            )
            self.call("fill_form", [output.getvalue()], fields=values, error=True)

    @unittest.skipUnless(
        HAS_WORKFLOWS and os.environ.get("ASH_TEST_PDF_WORKER"),
        "Requires the native PDF worker",
    )
    def test_compare_aligns_pages_and_reports_text_visual_and_size_changes(self):
        from reportlab.pdfgen.canvas import Canvas

        def packet(items):
            buf = io.BytesIO()
            canvas = Canvas(buf, pagesize=(300, 600), invariant=1)
            for text in items:
                canvas.setPageSize((300, 620 if text.endswith("+") else 600))
                canvas.drawString(25, 440, text.rstrip("*+"))
                if "*" in text:
                    canvas.setFillColorRGB(1, 0, 0)
                    canvas.rect(120, 160, 40, 34, fill=1)
                canvas.showPage()
            canvas.save()
            return buf.getvalue()

        a = packet(
            ["Cover", "Section A: total 150", "Drawing", "Section B", "Appendix", "End"]
        )
        b = packet(
            ["Cover", "Intro", "Section A: total 250", "Drawing*", "Section B", "End"]
        )
        result = self.call("compare", [a, b], offset=0)
        self.assertEqual(result["revision_sha256"], hashlib.sha256(b).hexdigest())
        self.assertEqual(
            (
                result["unchanged"],
                result["changed"],
                result["added"],
                result["removed"],
            ),
            (3, 2, 1, 1),
        )
        added, amount, seal, removed = result["changes"]
        self.assertEqual([added["before_page"], added["after_page"]], [None, 2])
        self.assertEqual([removed["before_page"], removed["after_page"]], [5, None])
        self.assertEqual(amount["text_edits"], [dict(before="150", after="250")])
        self.assertFalse(seal["text_changed"])
        self.assertTrue(seal["visual_changed"])
        self.assertGreater(seal["changed_pixels"], 0)
        self.assertEqual(len(seal["regions"]), 1)
        self.assertAlmostEqual(seal["regions"][0]["x"], 0.4, delta=0.01)
        for key, number, digest in [
            ("before_citation", 3, result["sha256"]),
            ("after_citation", 4, result["revision_sha256"]),
        ]:
            self.assertTrue(
                seal[key].startswith(f"#page={number}&sha256={digest}&rect=")
            )
        self.assertEqual(self.call("compare", [a, a], offset=0)["changes"], [])
        self.assertEqual(
            self.call("compare", [a, b], offset=2)["changes"], [seal, removed]
        )
        resized = self.call(
            "compare", [packet(["Cover"]), packet(["Cover+"])], offset=0
        )
        self.assertTrue(resized["changes"][0]["size_changed"])
        self.call("compare", [a, b], offset=0, error=True, old=True)
        self.call("compare", [a, b], offset=10, error=True)
        self.call("compare", [a, b"invalid"], offset=0, error=True)

    @unittest.skipUnless(
        HAS_WORKFLOWS
        and os.environ.get("ASH_TEST_PDF_WORKER")
        and os.environ.get("ASH_FILE_COMPANION_ENTRY"),
        "Requires the native PDF worker and managed OCR entry",
    )
    def test_searchable_copy_alignment_across_crop_and_rotations(self):
        from pypdf import PdfReader
        from base64 import b64decode

        scan = rotated_scan()
        saved = self.call(
            "make_searchable",
            [scan],
            language="chi_sim+eng",
            pages=[],
            include_mixed=False,
        )
        checks = self.last_result["verification"]
        self.assertEqual([p["page"] for p in checks["ocr_pages"]], [1, 2, 3, 4])
        self.check_external_readers(scan, saved, 4)
        self.assertIn("visible_pixels", checks["checks"])
        self.assertIn("recognized_text", checks["checks"])
        doc = PdfReader(io.BytesIO(saved))
        self.assertEqual([p.rotation for p in doc.pages], [0, 90, 180, 270])
        for page in doc.pages:
            text = page.extract_text()
            for query in ["English Report 2026", "\u4e2d\u6587\u6d4b\u8bd5"]:
                self.assertIn(query, text)
        client = NativePageTest()
        for query in ["2026", "\u4e2d\u6587\u6d4b\u8bd5"]:
            result = client.invoke(
                saved,
                "search",
                None,
                query=query,
                match_case=False,
                whole_word=False,
                cursor=None,
            )
            self.assertEqual(result["sparse_image_pages"], [])
            matches = result["matches"]
            self.assertEqual([m["page"] for m in matches], [1, 2, 3, 4])
            for match in matches:
                self.assertTrue(match["bounds"])
                if query == "2026":
                    bounds = match["bounds"][0]
                    self.assertAlmostEqual(bounds["x"] * 2048, 1077, delta=16)
                    self.assertAlmostEqual(bounds["y"] * 878, 483, delta=20)
        for original in [scan, saved]:
            client.invoke(original, "read", 1, render=True)
            pixels = b64decode(client.last_content[1]["data"])
            if original is scan:
                before = pixels
            else:
                self.assertEqual(before, pixels)
        for data, pages in [(saved, []), (scan, [0]), (scan, [1, 1]), (scan, [5])]:
            self.call(
                "make_searchable",
                [data],
                language="eng",
                pages=pages,
                include_mixed=False,
                error=True,
            )

    @unittest.skipUnless(
        HAS_WORKFLOWS
        and os.environ.get("ASH_TEST_PDF_WORKER")
        and os.environ.get("ASH_FILE_COMPANION_ENTRY"),
        "Requires the native PDF worker and managed OCR entry",
    )
    def test_sparse_and_blank_scans_preserve_native_text_and_reject_stale_inputs(self):
        from pypdf import PdfReader, PdfWriter
        from reportlab.pdfgen.canvas import Canvas

        original = Path(__file__).with_name("scan.pdf").read_bytes()
        doc = PdfReader(io.BytesIO(original))
        overlay = io.BytesIO()
        c = Canvas(overlay, pagesize=(560, 240), invariant=1)
        c.drawString(10, 221, "Header")
        c.showPage()
        c.save()
        w = PdfWriter()
        first = w.add_page(doc.pages[0])
        first.merge_page(PdfReader(overlay).pages[0])
        w.add_page(doc.pages[1])
        buf = io.BytesIO()
        w.write(buf)
        mixed = buf.getvalue()
        self.call(
            "make_searchable",
            [mixed],
            language="eng",
            pages=[1],
            include_mixed=False,
            error=True,
        )
        self.call(
            "make_searchable",
            [mixed],
            language="eng",
            pages=[1],
            include_mixed=True,
            error=True,
            old=True,
        )
        output = self.call(
            "make_searchable", [mixed], language="eng", pages=[], include_mixed=True
        )
        checks = self.last_result["verification"]
        self.assertEqual(checks["skipped_pages"], [dict(page=2, reason="no_new_words")])
        text = PdfReader(io.BytesIO(output)).pages[0].extract_text()
        self.assertEqual(text.count("Header"), 1)
        self.assertEqual(text.count("2026"), 1)

    @unittest.skipUnless(HAS_WORKFLOWS, "Before form filling")
    def test_inherited_form_names_locked_widgets_and_original_appearances(self):
        from pypdf import PdfWriter, PdfReader
        from pypdf.generic import (
            ArrayObject,
            BooleanObject,
            DictionaryObject,
            NameObject,
            NumberObject,
            TextStringObject,
        )

        for auto in [True, False]:
            writer = PdfWriter(clone_from=io.BytesIO(self.form_sample()))
            form = writer.root_object["/AcroForm"]
            form[NameObject("/NeedAppearances")] = BooleanObject(auto)
            fields = form["/Fields"]
            # A typed parent owns the field flags and right alignment of the widget.
            child = fields[0].get_object()
            parent = DictionaryObject(
                {
                    NameObject("/T"): TextStringObject("person"),
                    NameObject("/FT"): child.pop("/FT"),
                    NameObject("/Ff"): child.pop("/Ff"),
                    NameObject("/Q"): NumberObject(2),
                    NameObject("/Kids"): ArrayObject([fields[0]]),
                }
            )
            fields[0] = writer._add_object(parent)
            child[NameObject("/Parent")] = fields[0]
            fields[1].get_object().pop("/AP")
            fields[2].get_object()[NameObject("/F")] = NumberObject(512)
            # Two labels exporting the same value cannot be selected by value alone.
            choice = fields[4].get_object()
            choice["/Opt"].append(choice["/Opt"][0])
            buf = io.BytesIO()
            writer.write(buf)
            data = buf.getvalue()
            inventory = self.call("form_fields", [data], offset=0)
            values = {f["name"]: f for f in inventory["fields"]}
            self.assertTrue(values["person.name"]["required"])
            self.assertEqual(values["agree"]["reason"], "hidden_or_locked")
            self.assertEqual(values["city"]["reason"], "ambiguous_choice")
            saved = self.call(
                "fill_form",
                [data],
                fields=[
                    dict(name="person.name", value="Ada"),
                    dict(name="agree", value="/Yes"),
                ],
            )
            verified = self.last_result["verification"]
            self.assertEqual(
                verified["skipped_fields"],
                [{"name": "agree", "reason": "hidden_or_locked"}],
            )
            self.assertEqual(bool(verified["warnings"]), auto)
            restored = PdfReader(io.BytesIO(saved))
            self.assertEqual(
                restored.root_object["/AcroForm"]["/NeedAppearances"].value, auto
            )
            self.assertEqual(restored.get_fields()["person.name"]["/V"], "Ada")
            self.assertEqual(restored.get_fields()["fixed"]["/V"], "seed")

    @unittest.skipUnless(
        HAS_WORKFLOWS and os.environ.get("ASH_TEST_PDF_WORKER"),
        "Requires the native PDF worker",
    )
    def test_comparison_does_not_drop_faint_marks_or_confuse_continuations(self):
        from reportlab.pdfgen.canvas import Canvas

        def packet(mark):
            data = io.BytesIO()
            canvas = Canvas(data, pagesize=(200, 300), invariant=1)
            for page in range(42):
                canvas.drawString(10, 240, f"Page {page + 1}")
                if mark:
                    canvas.setFillGray(0.98)
                    canvas.rect(70, 120, 25, 15, fill=1, stroke=0)
                canvas.showPage()
            canvas.save()
            return data.getvalue()

        files = [packet(False), packet(True)]
        first = self.call("compare", files, offset=0)
        self.assertEqual(first["changed"], 42)
        self.assertEqual(first["next_offset"], 40)
        last = self.call("compare", files, offset=first["next_offset"])
        self.assertIsNone(last["next_offset"])
        changed = first["changes"] + last["changes"]
        self.assertEqual([c["after_page"] for c in changed], list(range(1, 43)))
        for edit in changed:
            self.assertTrue(edit["visual_changed"])
            self.assertFalse(edit["text_changed"])
            self.assertGreater(edit["changed_pixels"], 0)
            self.assertAlmostEqual(edit["regions"][0]["x"], 0.35, delta=0.01)
            self.assertIn("&rect=", edit["after_citation"])

    @unittest.skipUnless(
        HAS_WORKFLOWS
        and os.environ.get("ASH_TEST_PDF_WORKER")
        and os.environ.get("ASH_FILE_COMPANION_ENTRY"),
        "Requires the native PDF worker and managed OCR entry",
    )
    def test_cancel_during_real_ocr_leaves_no_copy_and_accepts_a_new_call(self):
        self.check_cancelled_export(
            "make_searchable",
            rotated_scan(),
            4,
            language="chi_sim+eng",
            pages=[],
            include_mixed=False,
        )

    @PREPARE
    def test_cancelled_preparation_clears_private_files_and_accepts_a_retry(self):
        from pypdf import PdfReader
        from reportlab.pdfgen.canvas import Canvas

        source = io.BytesIO()
        canvas = Canvas(source, pagesize=(420, 310), pageCompression=0, invariant=1)
        for page in range(96):
            for row in range(12):
                canvas.drawString(30, 30 + 18 * row, f"Repeated content {page} {row}")
            canvas.showPage()
        canvas.save()
        mark = dict(page=1, bounds=dict(x=0.03, y=0.08, width=0.85, height=0.5))
        for name, options in (
            ("compress", dict(allow_lossy=True, target_bytes=1)),
            ("crop", dict(bounds=None, pages=[], padding=6)),
            ("redact", dict(regions=[mark])),
            ("sanitize", dict(remove=["metadata"])),
        ):
            with self.subTest(name=name):
                self.check_cancelled_export(name, source.getvalue(), 96, **options)
                retry = self.call(name, [self.sharing_sample()], **options)
                self.assertEqual(
                    len(PdfReader(io.BytesIO(retry), strict=True).pages), 2
                )

    def check_cancelled_export(self, name, data, page_count, **options):
        import time

        with tempfile.TemporaryDirectory(prefix="ash-file-tool-") as tmp:
            root = Path(tmp)
            path = root / "output"
            src = root / "input-0"
            src.write_bytes(data)
            args = dict(
                path=str(path),
                source_files=[
                    dict(
                        path=str(src), expected_sha256=hashlib.sha256(data).hexdigest()
                    )
                ],
                **options,
            )
            params = dict(
                name=name,
                arguments=args,
                _meta={"ash/file": dict(version=2, output=str(path))},
            )

            def send(**request):
                self.process.stdin.write(
                    (json.dumps(dict(jsonrpc="2.0", **request)) + "\n").encode()
                )
                self.process.stdin.flush()

            send(id=7, method="tools/call", params=params)
            # Wait for a rendered page or the second snapshot opened for
            # verification. A queued cancellation must also discard its job.
            readback = name in ("compress", "sanitize")
            pattern = "ash-pdf-read-*/" + ("source.pdf" if readback else "page.png")
            deadline = time.monotonic() + 20
            while len(list(Path(self.work).glob(pattern))) < (2 if readback else 1):
                if time.monotonic() > deadline:
                    self.fail(f"{name} did not reach the expected processing stage")
                time.sleep(0.01)
            send(id=8, method="tools/call", params=params)
            send(method="notifications/cancelled", params=dict(requestId=8))
            send(method="notifications/cancelled", params=dict(requestId=7))
            for request_id in (7, 8):
                result = json.loads(self.process.stdout.readline())
                self.assertEqual(result["id"], request_id)
                self.assertEqual(result["error"]["code"], -32800)
            self.assertFalse(path.exists())
            self.assertEqual(src.read_bytes(), data)
            self.assertFalse(list(Path(self.work).glob("ash-pdf-read-*")))
            self.assertEqual(self.call("inspect", [data])["page_count"], page_count)

    @unittest.skipUnless(
        HAS_WORKFLOWS
        and os.environ.get("ASH_TEST_PDF_WORKER")
        and os.environ.get("ASH_FILE_COMPANION_ENTRY"),
        "Requires the native PDF worker and managed OCR entry",
    )
    def test_ocr_export_resets_state_across_different_images_and_restarts(self):
        from pypdf import PdfReader, PdfWriter
        from PIL import Image, ImageDraw, ImageFont
        from reportlab.pdfgen.canvas import Canvas
        from reportlab.lib.utils import ImageReader

        def scan(words):
            image = Image.new("RGB", (1400, 450), "white")
            ImageDraw.Draw(image).text(
                (65, 105), words, fill="black", font=ImageFont.load_default(size=115)
            )
            reserve = io.BytesIO()
            canvas = Canvas(reserve, pagesize=(700, 225), invariant=1)
            canvas.drawImage(ImageReader(image), 0, 0, width=700, height=225)
            canvas.showPage()
            canvas.save()
            return PdfReader(reserve).pages[0]

        first, second, blank = scan("Report 2026"), scan("Invoice 4085"), scan("")
        writer = PdfWriter()
        for page in [first, second] + [blank] * 18 + [second, first]:
            writer.add_page(page)
        buf = io.BytesIO()
        writer.write(buf)
        saved = self.call(
            "make_searchable",
            [buf.getvalue()],
            pages=[],
            language="eng",
            include_mixed=False,
        )
        verified = self.last_result["verification"]
        self.assertEqual([p["page"] for p in verified["ocr_pages"]], [1, 2, 21, 22])
        self.assertEqual(
            [p["page"] for p in verified["skipped_pages"]], list(range(3, 21))
        )
        pages = PdfReader(io.BytesIO(saved)).pages
        for page in (0, 1, 20, 21):
            text = pages[page].extract_text()
            invoice = page in (1, 20)
            self.assertIn("4085" if invoice else "2026", text)
            self.assertNotIn("2026" if invoice else "4085", text)
        self.call(
            "make_searchable",
            [saved],
            pages=[1, 2],
            language="eng",
            include_mixed=True,
            error=True,
        )

    @unittest.skipUnless(HAS_WORKFLOWS, "Before visual page planning")
    def test_organize_maximum_sources_and_pages_with_independent_rotations(self):
        from pypdf import PdfReader, PdfWriter

        sources = []
        for index in range(32):
            writer = PdfWriter()
            writer.add_blank_page(width=300 + index, height=450)
            out = io.BytesIO()
            writer.write(out)
            sources.append(out.getvalue())

        plan = [
            dict(kind="page", source=i % 32 + 1, page=1, rotation=i // 32 % 4 * 90)
            for i in range(2000)
        ]
        result = self.call("organize", sources, pages=plan, attachments="omit")
        saved = PdfReader(io.BytesIO(result))
        self.assertEqual(self.last_result["page_count"], len(plan))
        self.assertEqual(len(saved.pages), len(plan))
        for page, spec in zip(saved.pages, plan, strict=True):
            self.assertEqual(page.mediabox.width, 299 + spec["source"])
            self.assertEqual(page.mediabox.height, 450)
            self.assertEqual(page.rotation, spec["rotation"])
        self.call(
            "organize",
            sources,
            pages=plan + [plan[0]],
            attachments="omit",
            error=True,
        )
        self.call(
            "organize",
            sources + [sources[0]],
            pages=plan[:32] + [dict(kind="page", source=33, page=1, rotation=0)],
            attachments="omit",
            error=True,
        )

    def sharing_sample(self):
        from pypdf import PdfReader, PdfWriter
        from pypdf.annotations import Link, Text
        from pypdf.generic import (
            ArrayObject,
            NameObject,
            DictionaryObject,
            DecodedStreamObject,
            TextStringObject,
            RectangleObject,
        )
        from reportlab.pdfgen.canvas import Canvas

        source = io.BytesIO()
        canvas = Canvas(source, pagesize=(400, 300), pageCompression=0, invariant=1)
        canvas.setFont("Helvetica", 22)
        canvas.drawString(40, 180, "VISIBLESECRET")
        canvas.drawString(40, 50, "Public caption")
        hidden = canvas.beginText(40, 100)
        hidden.setTextRenderMode(3)
        hidden.textOut("INVISIBLESECRET")
        canvas.drawText(hidden)
        canvas.showPage()
        canvas.drawString(40, 100, "Unmarked page")
        canvas.showPage()
        canvas.save()
        writer = PdfWriter(clone_from=PdfReader(source))
        writer.add_metadata({"/Title": "SECRETINFO"})
        writer.add_attachment("secretFile.txt", b"SECRETFILEDATA")
        writer.add_annotation(
            0, Link(rect=(20, 10, 260, 36), url="https://example.invalid/SECRETURL")
        )
        writer.add_annotation(0, Text(rect=(310, 10, 328, 28), text="SECRETNOTE"))
        catalog = writer.root_object
        page = writer.pages[0]
        spec = catalog["/Names"]["/EmbeddedFiles"]["/Names"][1]
        page[NameObject("/AF")] = ArrayObject([spec])
        page["/Annots"].append(
            writer._add_object(
                DictionaryObject(
                    {
                        NameObject("/Type"): NameObject("/Annot"),
                        NameObject("/Subtype"): NameObject("/FileAttachment"),
                        NameObject("/FS"): spec,
                        NameObject("/Rect"): RectangleObject([330, 10, 350, 30]),
                    }
                )
            )
        )
        script = writer._add_object(
            DictionaryObject(
                {
                    NameObject("/S"): NameObject("/JavaScript"),
                    NameObject("/JS"): TextStringObject("SECRETSCRIPT"),
                }
            )
        )
        catalog[NameObject("/OpenAction")] = script
        page[NameObject("/AA")] = DictionaryObject({NameObject("/O"): script})
        for owner, key in ((catalog, "SECRETXML"), (page, "SECRETPAGEXML")):
            xml = DecodedStreamObject()
            xml[NameObject("/Type")] = NameObject("/Metadata")
            xml[NameObject("/Subtype")] = NameObject("/XML")
            xml.set_data(
                f'<x:xmpmeta xmlns:x="adobe:ns:meta/">{key}</x:xmpmeta>'.encode()
            )
            owner[NameObject("/Metadata")] = writer._add_object(xml)
        writer.generate_file_identifiers()
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()

    def check_preparation_js(self, kind, saved, sizes):
        """Check physical viewports, extracted text and interactive data."""
        if not os.environ.get("ASH_TEST_PDFJS"):
            return

        path = Path(self.work) / "prepared.pdf"
        path.write_bytes(saved)
        subprocess.run(
            ["node", Path(__file__).with_name("interop.mjs"), path],
            input=json.dumps(dict(pages=len(sizes), kind=kind, sizes=sizes)).encode(),
            check=True,
            timeout=45,
        )
        return path

    def check_preparation_readers(self, kind, saved, sizes):
        """Exercise independent PDF.js parsing and Poppler rasterization."""
        from PIL import Image

        path = self.check_preparation_js(kind, saved, sizes)
        if path is None:
            return
        root = path.parent
        subprocess.run(
            ["pdftoppm", "-cropbox", "-r", "144", "-png", path, root / "prepared"],
            check=True,
            capture_output=True,
            timeout=30,
        )
        for i, (w, h) in enumerate(sizes, 1):
            with Image.open(root / f"prepared-{i}.png") as pixels:
                self.assertEqual(pixels.size, (round(2 * w), round(2 * h)))
                if kind == "redact" and i == 1:
                    self.assertIsNone(pixels.crop((60, 160, 710, 278)).getbbox())
                    self.assertIsNotNone(
                        pixels.crop((65, 450, 500, 510))
                        .convert("L")
                        .point(lambda v: 255 - v)
                        .getbbox()
                    )
                if kind == "rotated":
                    self.assertIsNone(pixels.crop((150, 100, 580, 270)).getbbox())
                    self.assertEqual(pixels.getpixel((1000, 30)), (255, 255, 255))
        if kind == "redact":
            info = subprocess.check_output(["pdfinfo", path], timeout=30)
            self.assertNotIn(b"SECRET", info)
            self.assertRegex(info, rb"Metadata Stream:\s+no")

    @PREPARE
    def test_cleanup_retains_only_unselected_structures_and_no_old_revision(self):
        from itertools import combinations

        from pypdf import PdfReader, PdfWriter

        data = self.sharing_sample()
        update = PdfWriter(io.BytesIO(data), incremental=True)
        update.add_metadata({"/Title": "NEWSECRETINFO"})
        with io.BytesIO() as out:
            update.write(out)
            data = out.getvalue()
        self.assertIn(b"/Prev", data)
        indicators = self.call("inspect", [data])["privacy"]
        self.assertTrue(all(indicators.values()))
        self.assertEqual(indicators["annotations"], 3)
        self.assertEqual(self.call("inspect", [data])["privacy"], indicators)
        self.assertEqual(
            set(indicators),
            {"metadata", "attachments", "actions", "links", "annotations"},
        )
        for choice in (
            list(keys)
            for size in range(1, len(indicators) + 1)
            for keys in combinations(indicators, size)
        ):
            with self.subTest(choice=choice):
                saved = self.call("sanitize", [data], remove=choice)
                result = self.last_result["verification"]["cleanup"]
                self.assertEqual(indicators, result["before"])
                self.assertEqual(
                    self.call("inspect", [saved])["privacy"], result["after"]
                )
                self.assertTrue(all(result["after"][key] == 0 for key in choice))
                pdf = PdfReader(io.BytesIO(saved), strict=True)
                self.assertNotIn("/Prev", pdf.trailer)
                for tag in (b"SECRETINFO", b"SECRETXML", b"SECRETPAGEXML"):
                    self.assertEqual(tag in saved, "metadata" not in choice)
                self.assertEqual("/ID" in pdf.trailer, "metadata" not in choice)
                self.assertEqual(
                    b"SECRETFILEDATA" in saved, "attachments" not in choice
                )
                self.assertEqual(b"SECRETSCRIPT" in saved, "actions" not in choice)
                self.assertEqual(
                    b"SECRETURL" in saved,
                    not set(choice).intersection(["links", "annotations"]),
                )
                self.assertEqual(b"SECRETNOTE" in saved, "annotations" not in choice)
                self.assertIn("VISIBLESECRET", pdf.pages[0].extract_text())
                self.assertIn("INVISIBLESECRET", pdf.pages[0].extract_text())
                self.assertEqual(
                    len(pdf.pages[0].annotations or []),
                    0
                    if "annotations" in choice
                    else 3 - int("attachments" in choice) - int("links" in choice),
                )
        self.check_preparation_readers("sanitize", saved, [[400, 300]] * 2)

    @PREPARE
    def test_redaction_rebuilds_every_page_and_discards_hidden_text_and_files(self):
        from pypdf import PdfReader
        from PIL import Image

        data = self.sharing_sample()
        marks = [dict(page=1, bounds=dict(x=0.05, y=0.2, width=0.9, height=0.3))]
        saved = self.call("redact", [data], regions=marks)
        self.assertEqual(
            self.last_result["verification"]["redaction"], dict(pages=[1], regions=1)
        )
        self.assertFalse(any(self.call("inspect", [saved])["privacy"].values()))
        self.assertNotIn(b"SECRET", saved)
        pdf = PdfReader(io.BytesIO(saved), strict=True)
        self.assertEqual(set(pdf.trailer), {"/Root", "/Size"})
        for n, page in enumerate(pdf.pages):
            self.assertFalse(page.extract_text())
            self.assertFalse(page.annotations)
            self.assertEqual(set(page["/Resources"]), {"/XObject"})
            obj = page["/Resources"]["/XObject"]["/PageImage"]
            image = Image.frombytes(
                "RGB", (obj["/Width"], obj["/Height"]), obj.get_data()
            )
            self.assertEqual(
                image.getpixel((1000, 550)), (255, 255, 255) if n else (0, 0, 0)
            )
            self.assertIsNone(
                image.crop((0, 0, 100, 60))
                .convert("L")
                .point(lambda v: 255 - v)
                .getbbox()
            )
        self.check_preparation_readers("redact", saved, [[400, 300]] * 2)

    @PREPARE
    def test_rotated_nonzero_crop_and_masks_use_displayed_coordinates(self):
        from pypdf import PdfReader
        from PIL import Image

        data = rotated_scan()
        bounds = dict(x=0.1, y=0.15, width=0.5, height=0.5)
        saved = self.call("crop", [data], pages=[4, 1, 2, 3], bounds=bounds, padding=0)
        self.assertEqual(
            self.last_result["verification"]["crop"],
            dict(changed=4, selected=4, blank=[]),
        )
        boxes = [
            [86, 119, 366, 239],
            [66, 91, 186, 371],
            [254, 71, 534, 191],
            [114, 259, 234, 539],
        ]
        for i, page in enumerate(PdfReader(io.BytesIO(saved)).pages):
            self.assertEqual(page.rotation, i * 90)
            self.assertEqual(list(page.cropbox), boxes[i])
        self.check_preparation_readers("crop", saved, [[280, 120]] * 4)
        saved = self.call(
            "redact", [data], regions=[dict(page=i, bounds=bounds) for i in range(1, 5)]
        )
        for page in PdfReader(io.BytesIO(saved)).pages:
            obj = page["/Resources"]["/XObject"]["/PageImage"]
            image = Image.frombytes(
                "RGB", (obj["/Width"], obj["/Height"]), obj.get_data()
            )
            self.assertIsNone(image.crop((206, 133, 1228, 568)).getbbox())
            self.assertEqual(image.getpixel((1950, 20)), (255, 255, 255))
        self.check_preparation_readers("rotated", saved, [[560, 240]] * 4)

    @PREPARE
    def test_compress_without_reducing_quality_and_stop_at_verified_target(self):
        from pypdf import PdfReader, PdfWriter
        from reportlab.pdfgen.canvas import Canvas

        buf = io.BytesIO()
        canvas = Canvas(buf, pagesize=(400, 300), pageCompression=0, invariant=1)
        for i in range(100):
            canvas.drawString(20, 20 + i * 2, "Highly compressible page content")
        canvas.showPage()
        canvas.save()
        raw = buf.getvalue()
        saved = self.call("compress", [raw], target_bytes=0, allow_lossy=False)
        self.assertLess(len(saved), len(raw))
        self.assertFalse(self.last_result["verification"]["compression"]["lossy"])
        self.assertEqual(
            PdfReader(io.BytesIO(raw)).pages[0].extract_text(),
            PdfReader(io.BytesIO(saved)).pages[0].extract_text(),
        )
        data = Path(__file__).with_name("scan.pdf").read_bytes()

        def attempt(target, lossy, source=data):
            saved = self.call(
                "compress", [source], target_bytes=target, allow_lossy=lossy
            )
            proof = self.last_result["verification"]["compression"]
            self.assertEqual(proof["input_bytes"], len(source))
            self.assertEqual(proof["output_bytes"], len(saved))
            self.assertLessEqual(len(saved), len(source))
            self.assertEqual(proof["unchanged"], source == saved)
            self.assertEqual(proof["target_met"], target == 0 or len(saved) <= target)
            self.assertEqual(proof["target_bytes"], target)
            self.assertLessEqual(proof["attempts"], 5)
            return saved, proof

        packed, proof = attempt(1, False)
        self.assertLess(len(packed), len(data))
        self.assertEqual(packed[:8], data[:8])
        self.assertFalse(proof["lossy"])
        minimal = PdfWriter()
        minimal.add_blank_page(width=300, height=200)
        with io.BytesIO() as out:
            minimal.write(out)
            same, proof = attempt(1, False, out.getvalue())
            self.assertEqual(same, out.getvalue())
        self.assertFalse(proof["target_met"])
        self.assertTrue(proof["unchanged"])
        self.assertEqual(proof["attempts"], 1)
        smaller, proof = attempt(25000, True)
        self.assertLessEqual(len(smaller), 25000)
        self.assertTrue(proof["lossy"])
        self.assertGreater(proof["images"], 0)
        self.assertTrue(proof["target_met"])
        self.check_preparation_readers("compress", smaller, [[560, 240]] * 2)
        smallest, proof = attempt(1, True)
        self.assertLessEqual(len(smallest), len(smaller))
        self.assertFalse(proof["target_met"])
        self.assertEqual(proof["attempts"], 5)
        self.assertEqual(attempt(1, True)[0], smallest)

    @PREPARE
    def test_compression_never_quantizes_a_separate_transparency_mask(self):
        import random

        from PIL import Image, ImageDraw
        from pypdf import PdfReader, PdfWriter
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfgen.canvas import Canvas

        rng = random.Random(51762)
        size = (512, 256)
        alpha = Image.frombytes(
            "L", size, bytes(rng.randrange(222, 256) for _ in range(size[0] * size[1]))
        )
        draw = ImageDraw.Draw(alpha)
        for x in range(7, 64, 2):
            draw.line((x, 0, x, 128), fill=0)
        rgba = Image.new("RGBA", size, (25, 56, 36, 255))
        rgba.putalpha(alpha)
        buf = io.BytesIO()
        canvas = Canvas(buf, pagesize=size, invariant=1)
        canvas.drawImage(ImageReader(rgba), 0, 0, *size, mask="auto")
        canvas.save()

        def mask(doc):
            images = doc.pages[0]["/Resources"]["/XObject"]
            return next(iter(images.values())).get_object()["/SMask"]

        writer = PdfWriter(clone_from=PdfReader(buf))
        # A missing /Decode has the same meaning as the default [0, 1].
        # The mask then looks like an ordinary grayscale image in isolation.
        mask(writer).pop("/Decode", None)
        out = io.BytesIO()
        writer.write(out)
        saved = self.call(
            "compress", [out.getvalue()], target_bytes=1, allow_lossy=True
        )
        self.assertFalse(self.last_result["verification"]["compression"]["lossy"])
        result = mask(PdfReader(io.BytesIO(saved), strict=True))
        self.assertEqual((result["/Width"], result["/Height"]), size)
        self.assertEqual(result.get_data(), alpha.tobytes())

    @PREPARE
    def test_auto_crop_ignores_blank_pages_and_preserves_unselected_pages(self):
        from pypdf import PdfReader

        data = Path(__file__).with_name("scan.pdf").read_bytes()
        auto = self.call("crop", [data], pages=[], bounds=None, padding=4)
        self.assertEqual(
            self.last_result["verification"]["crop"],
            dict(selected=2, changed=1, blank=[2]),
        )
        original = PdfReader(io.BytesIO(data))
        saved = PdfReader(io.BytesIO(auto))
        self.assertEqual(saved.pages[1].cropbox, original.pages[1].cropbox)
        self.assertLess(saved.pages[0].cropbox.width, original.pages[0].cropbox.width)
        padded = self.call("crop", [data], pages=[1], bounds=None, padding=16)
        wider = PdfReader(io.BytesIO(padded))
        self.assertGreater(wider.pages[0].cropbox.width, saved.pages[0].cropbox.width)
        manual = self.call(
            "crop",
            [data],
            pages=[2],
            bounds=dict(x=0, y=0.5, width=1, height=0.5),
            padding=0,
        )
        half = PdfReader(io.BytesIO(manual))
        self.assertEqual(half.pages[0].cropbox, original.pages[0].cropbox)
        self.assertEqual(
            half.pages[1].cropbox.height, original.pages[1].cropbox.height / 2
        )
        # Crop is reversible, even when the visible content is hidden.
        for before, after in zip(original.pages, half.pages, strict=True):
            self.assertEqual(
                before.get_contents().get_data(), after.get_contents().get_data()
            )

    @PREPARE
    def test_preparation_requires_current_safe_sources_and_new_paths(self):
        from pypdf import PdfWriter
        from pypdf.generic import NameObject, DictionaryObject

        data = self.sharing_sample()
        form = self.form_sample()
        writer = PdfWriter()
        writer.add_blank_page(width=640, height=480)
        writer.root_object[NameObject("/Perms")] = DictionaryObject()
        with io.BytesIO() as out:
            writer.write(out)
            restricted = out.getvalue()
        writer.encrypt("sample")
        with io.BytesIO() as out:
            writer.write(out)
            encrypted = out.getvalue()
        box = dict(x=0, y=0, width=1, height=1)
        for name, args in (
            ("compress", dict(target_bytes=10000, allow_lossy=False)),
            ("redact", dict(regions=[dict(page=1, bounds=box)])),
            ("sanitize", dict(remove=["metadata"])),
            ("crop", dict(bounds=None, pages=[], padding=8)),
        ):
            with self.subTest(name=name):
                for source in (form, restricted, encrypted, b"%PDF-broken"):
                    self.call(name, [source], error=True, **args)
                self.call(name, [data], error=True, old=True, **args)
                self.call(name, [data], error=True, existing=True, **args)
                self.call(name, [data, data], error=True, **args)
        for rect in (
            dict(box, width=0),
            dict(box, x=0.1),
            dict(box, y=-0.1),
            dict(box, width=True),
            dict(box, height=float("nan")),
        ):
            self.call("crop", [data], pages=[1], bounds=rect, padding=0, error=True)
            self.call("redact", [data], regions=[dict(page=1, bounds=rect)], error=True)
        for regions in (
            [],
            [dict(page=3, bounds=box)],
            [dict(page=1, bounds=box)] * 1001,
        ):
            self.call("redact", [data], regions=regions, error=True)
        for remove in ([], ["metadata", "metadata"], ["scripts"]):
            self.call("sanitize", [data], remove=remove, error=True)
        for pages in ([1, 1], [3], [0], [True]):
            self.call("crop", [data], pages=pages, bounds=None, padding=8, error=True)
        self.call("crop", [data], pages=[], bounds=box, padding=1, error=True)
        self.call(
            "crop",
            [data],
            pages=[],
            bounds=dict(box, width=0.00001),
            padding=0,
            error=True,
        )
        for target in (-1, False, 2.5, 67108865):
            self.call(
                "compress", [data], target_bytes=target, allow_lossy=True, error=True
            )

    @PREPARE
    def test_cleanup_removes_private_objects_with_nonstandard_references(self):
        from pypdf import PdfReader, PdfWriter
        from pypdf.generic import NameObject, TextStringObject

        writer = PdfWriter()
        writer.add_blank_page(width=300, height=400)
        writer.add_metadata({"/Title": "PRIVATEINFO"})
        writer.add_attachment("file.txt", b"PRIVATEFILE")
        root = writer.root_object
        spec = root["/Names"]["/EmbeddedFiles"]["/Names"][1].get_object()
        payload = spec["/EF"]["/F"]
        # An embedded-file stream does not have to declare /Type.
        payload.pop("/Type", None)
        root[NameObject("/SharedStream")] = payload.indirect_reference
        root[NameObject("/SharedFile")] = spec.indirect_reference
        root[NameObject("/SharedInfo")] = writer._info.indirect_reference
        root[NameObject("/PublicNote")] = TextStringObject("KEEPTHIS")
        with io.BytesIO() as out:
            writer.write(out)
            data = out.getvalue()
        for choice in (["attachments"], ["metadata"], ["metadata", "attachments"]):
            with self.subTest(choice=choice):
                saved = self.call("sanitize", [data], remove=choice)
                catalog = PdfReader(io.BytesIO(saved), strict=True).root_object
                self.assertEqual(catalog["/PublicNote"], "KEEPTHIS")
                for category, names, secret in (
                    ("metadata", ["/SharedInfo"], b"PRIVATEINFO"),
                    ("attachments", ["/SharedStream", "/SharedFile"], b"PRIVATEFILE"),
                ):
                    self.assertEqual(secret in saved, category not in choice)
                    for name in names:
                        self.assertEqual(name in catalog, category not in choice)

    @PREPARE
    def test_preparation_preserves_physical_scale_and_padding_on_rotated_pages(self):
        from pypdf import PdfReader, PdfWriter
        from pypdf.generic import FloatObject, NameObject
        from reportlab.pdfgen.canvas import Canvas

        source = io.BytesIO()
        canvas = Canvas(source, pagesize=(400, 300), invariant=1)
        canvas.rect(100, 80, 200, 140, fill=True, stroke=False)
        canvas.showPage()
        canvas.save()
        writer = PdfWriter(clone_from=PdfReader(source))
        writer.pdf_header = "%PDF-1.6"
        page = writer.pages[0]
        page.rotation = 90
        page[NameObject("/UserUnit")] = FloatObject(2.5)
        with io.BytesIO() as out:
            writer.write(out)
            data = out.getvalue()
        # A physical padding of 15 points adds 6 source units per side.
        trimmed = []
        for padding in (0, 15):
            saved = self.call("crop", [data], pages=[], bounds=None, padding=padding)
            cropped = PdfReader(io.BytesIO(saved)).pages[0]
            self.assertEqual(cropped.user_unit, 2.5)
            trimmed.append(cropped.cropbox)
        for i in range(4):
            self.assertAlmostEqual(
                trimmed[1][i] - trimmed[0][i], -6 if i < 2 else 6, places=4
            )
        region = dict(page=1, bounds=dict(x=0.1, y=0.2, width=0.3, height=0.4))
        saved = self.call("redact", [data], regions=[region])
        copy = PdfReader(io.BytesIO(saved), strict=True)
        self.assertEqual(copy.pages[0].rotation, 0)
        self.assertEqual(copy.pages[0].user_unit, 2.5)
        self.assertGreaterEqual(copy.pdf_header, "%PDF-1.6")
        self.check_preparation_js("scaled", saved, [[750, 1000]])

    @PREPARE
    def test_redaction_refuses_a_single_nonblack_pixel_even_with_matching_hashes(self):
        from unittest.mock import patch

        with (
            patch.dict(sys.modules),
            patch.object(sys, "path", [str(ROOT / "server"), *sys.path]),
        ):
            import redaction
            from preparation import prepare
            from structure import Invalid

            original = self.sharing_sample()
            source = (original, hashlib.sha256(original).hexdigest())
            masks = [
                dict(page=1, bounds=dict(x=x, y=0.1, width=0.15, height=0.15))
                for x in (0, 0.4, 0.85)
            ]
            apply = redaction._mask

            def leave_one_pixel(image, rect):
                apply(image, rect)
                if rect[0] == 0.4:
                    image.putpixel((image.width // 2, image.height // 5), (0, 0, 1))

            # The hashes describe the defective pixels, so only an independent
            # check against the requested rectangles can detect the error.
            with patch.object(redaction, "_mask", leave_one_pixel):
                with self.assertRaisesRegex(Invalid, "completely black"):
                    prepare("redact", source, dict(regions=masks), io.BytesIO())

    @PREPARE
    def test_redaction_accepts_one_thousand_nonoverlapping_boxes(self):
        from pypdf import PdfReader
        from PIL import Image

        marks = [
            dict(page=1, bounds=dict(x=x / 40, y=y / 25, width=0.01, height=0.02))
            for y in range(25)
            for x in range(40)
        ]
        saved = self.call("redact", [self.sharing_sample()], regions=marks)
        self.assertEqual(
            self.last_result["verification"]["redaction"], dict(pages=[1], regions=1000)
        )
        page = PdfReader(io.BytesIO(saved), strict=True).pages[0]
        obj = page["/Resources"]["/XObject"]["/PageImage"]
        width, height = obj["/Width"], obj["/Height"]
        with Image.frombytes("RGB", (width, height), obj.get_data()) as pixels:
            for item in marks:
                box = item["bounds"]
                x, y = box["x"], box["y"]
                area = pixels.crop(
                    (
                        round(width * x),
                        round(height * y),
                        round(width * (x + box["width"])),
                        round(height * (y + box["height"])),
                    )
                )
                self.assertIsNone(area.getbbox(), box)
            self.assertEqual(pixels.getpixel((round(width * 0.02), 0)), (255, 255, 255))

    def test_catalog_and_unmediated_request(self):
        manifest = json.loads((ROOT / "plugin.json").read_bytes())["extensions"][
            "io.github.chogng.ash"
        ]
        tools = self.rpc("tools/list", {})["tools"]
        self.assertEqual(
            [t["name"] for t in tools], manifest["servers"]["pdf-files"]["tools"]
        )
        for tool in tools:
            self.assertEqual(tool["_meta"]["ash/toolNamespace"], "pdf")
            self.assertEqual(
                tool["annotations"]["readOnlyHint"],
                tool["name"] in READ_TOOLS,
            )
        reply = self.rpc(
            "tools/call",
            dict(
                name="create",
                arguments=dict(
                    path="unsafe.pdf",
                    source_files=[],
                    title="X",
                    paper="A4",
                    blocks=[dict(kind="heading", text="Title")],
                ),
            ),
        )
        self.assertTrue(reply["isError"])

    def test_create_table_and_literal_markup(self):
        from pypdf import PdfReader

        data = self.sample()
        pdf = PdfReader(io.BytesIO(data))
        self.assertEqual(len(pdf.pages), 2)
        self.assertIn("季度报告", pdf.pages[0].extract_text())
        self.assertIn("never", pdf.pages[1].extract_text())
        result = self.call("extract_tables", [data], page=1)
        self.assertEqual(len(result["tables"]), 1)
        self.assertEqual(result["tables"][0]["rows"], ROWS)
        self.assertEqual(result["tables"][0]["method"], "grid")
        self.assertFalse(result["truncated"])
        self.assertEqual(self.call("extract_tables", [data], page=2)["tables"], [])
        self.call("extract_tables", [data], page=3, error=True)

    def test_grid_drawn_one_cell_at_a_time(self):
        from reportlab.pdfgen.canvas import Canvas

        buf = io.BytesIO()
        canvas = Canvas(buf)
        rows = [["Code", "Note", "Total"], ["001", "", "12"], ["002", "Pen", "0"]]
        for i, row in enumerate(rows):
            for j, value in enumerate(row):
                x, y = 40 + 80 * j, 740 - 20 * i
                canvas.rect(x, y, 80, 20)
                if value:
                    canvas.drawString(x + 4, y + 5, value)
        canvas.save()
        result = self.call("extract_tables", [buf.getvalue()], page=1)
        self.assertEqual(len(result["tables"]), 1)
        self.assertEqual(result["tables"][0]["rows"], rows)
        self.assertEqual(result["tables"][0]["method"], "grid")
        if HAS_INSPECT:
            table = result["tables"][0]
            self.assertFalse(table["locations_truncated"])
            self.assertTrue(
                table["cell_locations"][1][1]["citation"].startswith(
                    result["citation"] + "&rect="
                )
            )

    @unittest.skipUnless(HAS_INSPECT, "Before positioned table extraction")
    def test_table_locations_use_displayed_crop_and_rotation(self):
        from pypdf import PdfReader, PdfWriter
        from pypdf.generic import RectangleObject
        from reportlab.pdfgen.canvas import Canvas

        buf = io.BytesIO()
        canvas = Canvas(buf, pagesize=(500, 500))
        for i in range(2):
            for j in range(2):
                x, y = 100 + 80 * j, 300 - 40 * i
                canvas.rect(x, y, 80, 40)
                canvas.drawString(x + 4, y + 10, f"R{i}C{j}")
        canvas.save()
        doc = PdfReader(io.BytesIO(buf.getvalue()))
        for rotation, expected in (
            (0, "125000,200000,325000,333333"),
            (90, "666667,125000,800000,325000"),
            (180, "675000,666667,875000,800000"),
            (270, "200000,675000,333333,875000"),
        ):
            writer = PdfWriter()
            page = writer.add_page(doc.pages[0])
            page.cropbox = RectangleObject([50, 100, 450, 400])
            page.rotation = rotation
            output = io.BytesIO()
            writer.write(output)
            result = self.call("extract_tables", [output.getvalue()], page=1)
            table = result["tables"][0]
            self.assertEqual(table["rows"][0][0], "R0C0")
            self.assertEqual(
                table["cell_locations"][0][0]["citation"],
                result["citation"] + "&rect=" + expected,
            )

    def test_alignment_and_no_text(self):
        from reportlab.pdfgen.canvas import Canvas

        buf = io.BytesIO()
        c = Canvas(buf)
        for y, left, right in [(740, "Item", "Total"), (720, "Pen", "12")]:
            c.drawString(40, y, left)
            c.drawString(180, y, right)
        c.showPage()
        c.showPage()
        c.save()
        data = buf.getvalue()
        table = self.call("extract_tables", [data], page=1)["tables"][0]
        self.assertEqual(
            table, dict(method="alignment", rows=[["Item", "Total"], ["Pen", "12"]])
        )
        self.assertFalse(self.call("extract_tables", [data], page=2)["text_layer"])

    def test_page_order_and_rotation(self):
        from pypdf import PdfReader

        original = self.sample()
        reverse = self.call("split", [original], pages=[2, 1])
        first = self.call("split", [original], pages=[1])
        joined = self.call("merge", [reverse, first])
        rotated = self.call("rotate", [joined], pages=[1, 3], degrees=90)
        pdf = PdfReader(io.BytesIO(rotated))
        self.assertEqual([p.rotation for p in pdf.pages], [90, 0, 90])
        self.assertIn("Second", pdf.pages[0].extract_text())
        self.assertIn("季度报告", pdf.pages[2].extract_text())
        again = self.call("rotate", [rotated], pages=[], degrees=270)
        self.assertEqual(
            [p.rotation for p in PdfReader(io.BytesIO(again)).pages], [0, 270, 0]
        )

    @unittest.skipUnless(HAS_INSPECT, "Before document preflight")
    def test_page_operations_verify_structure_and_destinations(self):
        from datetime import datetime, timezone

        from pypdf import PdfReader, PdfWriter
        from pypdf.annotations import Link
        from pypdf.generic import Fit, NameObject, NumberObject, TextStringObject

        w = PdfWriter()
        for width in (400, 450, 500):
            w.add_blank_page(width=width, height=700)
        parent = w.add_outline_item(title="Chapter", page_number=0)
        w.add_outline_item(title="Part", page_number=1, parent=parent)
        w.add_outline_item(title="Appendix", page_number=2, fit=Fit.xyz(23, 300, 1.5))
        w.add_annotation(
            page_number=0, annotation=Link(rect=(1, 2, 30, 50), target_page_index=2)
        )
        w.add_annotation(
            page_number=1,
            annotation=Link(rect=(10, 25, 80, 40), url="https://example.com"),
        )
        w.add_metadata({"/Title": "Board report", "/Department": "Policy"})
        attachment = w.add_attachment("appendix.txt", b"Appendix A")
        attachment.description = TextStringObject("Review")
        attachment.subtype = NameObject("/text/plain")
        attachment.size = NumberObject(10)
        attachment.creation_date = datetime(2024, 6, 12, 10, 25, tzinfo=timezone.utc)
        attachment.associated_file_relationship = NameObject("/Source")
        w.set_page_label(0, 2, style="/r")
        out = io.BytesIO()
        w.write(out)
        original = out.getvalue()
        info = self.call("inspect", [original])
        self.assertEqual(info["page_operations_blocked_by"], [])
        self.assertEqual(info["attachment_names"], ["appendix.txt"])
        self.assertEqual((info["bookmarks"], info["links"]), (3, 2))
        self.call("inspect", [original], old=True, error=True)

        def reopen(name, files, **params):
            data = self.call(name, files, **params)
            self.assertIn("page_content", self.last_result["verification"]["checks"])
            saved = PdfReader(io.BytesIO(data), strict=True)
            self.assertEqual(saved.metadata.title, "Board report")
            self.assertEqual(saved.metadata["/Department"], "Policy")
            return saved

        rotated = reopen("rotate", [original], pages=[2], degrees=90)
        self.assertEqual(rotated.page_labels, ["i", "ii", "iii"])
        self.assertEqual([p.rotation for p in rotated.pages], [0, 90, 0])
        self.assertEqual(rotated.get_destination_page_number(rotated.outline[1][0]), 1)
        self.assertEqual(rotated.attachments["appendix.txt"], [b"Appendix A"])

        selected = reopen("split", [original], pages=[3, 1])
        self.assertEqual(selected.page_labels, ["iii", "i"])
        self.assertEqual(
            [selected.get_destination_page_number(d) for d in selected.outline], [1, 0]
        )
        link = selected.pages[1].annotations[0].get_object()
        self.assertEqual(link["/Dest"][0], selected.pages[0].indirect_reference)
        self.assertEqual(selected.outline[-1].dest_array[1:], ["/XYZ", 23, 300, 1.5])
        copied = next(selected.attachment_list)
        self.assertEqual(copied.description, "Review")
        self.assertEqual(copied.creation_date, attachment.creation_date)
        self.assertEqual(copied.subtype, "/text/plain")
        self.assertEqual(copied.associated_file_relationship, "/Source")
        self.assertEqual(copied.size, 10)

        subset = reopen("split", [original], pages=[1, 2], attachments="omit")
        self.assertEqual(len(subset.pages[0].annotations or []), 0)
        self.assertFalse(subset.attachments)
        self.assertEqual(len(self.last_result["verification"]["warnings"]), 3)
        child = reopen("split", [original], pages=[2])
        self.assertIsNone(child.get_destination_page_number(child.outline[0]))
        self.assertEqual(child.get_destination_page_number(child.outline[1][0]), 0)

        merged = reopen("merge", [original, original])
        self.assertEqual(merged.get_destination_page_number(merged.outline[4][0]), 4)
        self.assertEqual(merged.page_labels, ["i", "ii", "iii"] * 2)
        self.assertEqual(merged.attachments["appendix (2).txt"], [b"Appendix A"])
        self.assertEqual(
            {a.alternative_name for a in merged.attachment_list},
            {"appendix.txt", "appendix (2).txt"},
        )
        self.assertTrue(self.last_result["verification"]["warnings"])

    @unittest.skipUnless(HAS_INSPECT, "Before layer preservation")
    def test_layer_defaults_and_page_bindings_survive_page_operations(self):
        from pypdf import PdfReader, PdfWriter
        from pypdf.generic import (
            ArrayObject,
            DecodedStreamObject,
            DictionaryObject,
            NameObject,
            TextStringObject,
        )

        def layered(base, alternate=False):
            writer = PdfWriter()
            page = writer.add_blank_page(width=200, height=100)
            writer.add_blank_page(width=200, height=100)
            groups = ArrayObject(
                [
                    writer._add_object(
                        DictionaryObject(
                            {
                                NameObject("/Type"): NameObject("/OCG"),
                                NameObject("/Name"): TextStringObject(title),
                            }
                        )
                    )
                    for title in ("Ink", "Guide")
                ]
            )
            properties = DictionaryObject(
                {NameObject(f"/L{i}"): group for i, group in enumerate(groups)}
            )
            page[NameObject("/Resources")] = DictionaryObject(
                {NameObject("/Properties"): properties}
            )
            stream = DecodedStreamObject()
            stream.set_data(
                b"/OC /L0 BDC 0 0 70 50 re f EMC /OC /L1 BDC 100 0 70 50 re f EMC"
            )
            page[NameObject("/Contents")] = writer._add_object(stream)
            defaults = DictionaryObject(
                {
                    NameObject("/BaseState"): NameObject(base),
                    NameObject("/Locked"): ArrayObject([groups[0]]),
                    NameObject("/Order"): ArrayObject(
                        [ArrayObject([TextStringObject("Print"), *groups])]
                    ),
                }
            )
            if base == "/ON":
                defaults[NameObject("/OFF")] = ArrayObject([groups[1]])
            else:
                defaults[NameObject("/ON")] = ArrayObject([groups[0]])
            layers = DictionaryObject(
                {
                    NameObject("/OCGs"): groups,
                    NameObject("/D"): defaults,
                }
            )
            if alternate:
                layers[NameObject("/Configs")] = ArrayObject(
                    [
                        DictionaryObject(
                            {NameObject("/Name"): TextStringObject("Alternate")}
                        )
                    ]
                )
            writer.root_object[NameObject("/OCProperties")] = layers
            data = io.BytesIO()
            writer.write(data)
            return data.getvalue()

        a, b = layered("/ON"), layered("/OFF")
        for source in (a, b):
            info = self.call("inspect", [source])
            self.assertEqual((info["layers"], info["hidden_layers"]), (2, 1))
        selected = self.call("split", [a], pages=[1])
        self.assertIn("layer_visibility", self.last_result["verification"]["checks"])
        self.assertTrue(
            any("layer" in m for m in self.last_result["verification"]["warnings"])
        )
        self.assertEqual(self.call("inspect", [selected])["hidden_layers"], 1)
        # Both sources have the same display names but distinct group objects
        # and opposite base states. Keep their page bindings independent.
        combined = self.call("merge", [selected, b])
        self.assertEqual(self.last_result["verification"]["layers"], 4)
        self.assertEqual(self.call("inspect", [combined])["hidden_layers"], 2)
        saved = PdfReader(io.BytesIO(combined))
        catalog = saved.root_object["/OCProperties"]
        groups = catalog["/OCGs"]
        defaults = catalog["/D"]
        self.assertEqual(len(set(groups)), 4)
        self.assertEqual(defaults["/ON"], groups[::2])
        self.assertEqual(defaults["/OFF"], groups[1::2])
        self.assertEqual(defaults["/Locked"], groups[::2])
        for index in (0, 1):
            bindings = saved.pages[index]["/Resources"]["/Properties"]
            local = groups[2 * index : 2 * index + 2]
            self.assertEqual([bindings.raw_get("/L0"), bindings.raw_get("/L1")], local)
            self.assertEqual(defaults["/Order"][index][1:], local)
        alternate = layered("/OFF", alternate=True)
        self.assertEqual(
            self.call("inspect", [alternate])["alternate_layer_configs"], 1
        )
        rotated = self.call("rotate", [alternate], pages=[1], degrees=90)
        self.assertEqual(self.call("inspect", [rotated])["alternate_layer_configs"], 1)
        self.call("merge", [a, alternate], error=True)

    @unittest.skipUnless(HAS_INSPECT, "Before document preflight")
    def test_named_destinations_remain_bound_to_their_source(self):
        from pypdf import PdfReader, PdfWriter
        from pypdf.annotations import Link
        from pypdf.generic import NameObject, TextStringObject, DictionaryObject

        def source(action):
            writer = PdfWriter()
            writer.add_blank_page(width=350, height=550)
            writer.add_blank_page(width=300, height=400)
            writer.add_named_destination("Details", 1)
            link = writer.add_annotation(
                page_number=0, annotation=Link(rect=(1, 2, 30, 50), target_page_index=1)
            )
            name = TextStringObject("Details")
            if action:
                del link["/Dest"]
                link[NameObject("/A")] = DictionaryObject(
                    {NameObject("/S"): NameObject("/GoTo"), NameObject("/D"): name}
                )
            else:
                link[NameObject("/Dest")] = name
            output = io.BytesIO()
            writer.write(output)
            return output.getvalue()

        a, b = source(False), source(True)
        saved = PdfReader(io.BytesIO(self.call("merge", [a, b])), strict=True)
        self.assertEqual(self.last_result["verification"]["named_destinations"], 2)
        self.assertEqual(
            saved.get_destination_page_number(saved.named_destinations["Details"]), 1
        )
        self.assertEqual(
            saved.get_destination_page_number(saved.named_destinations["Details (2)"]),
            3,
        )
        self.assertEqual(
            saved.pages[0].annotations[0].get_object()["/Dest"][0],
            saved.pages[1].indirect_reference,
        )
        self.assertEqual(
            saved.pages[2].annotations[0].get_object()["/A"]["/D"][0],
            saved.pages[3].indirect_reference,
        )
        split = PdfReader(io.BytesIO(self.call("split", [b], pages=[1])), strict=True)
        self.assertFalse(split.named_destinations)
        self.assertFalse(split.pages[0].annotations)
        reversed_pages = PdfReader(
            io.BytesIO(self.call("split", [b], pages=[2, 1])), strict=True
        )
        self.assertEqual(
            reversed_pages.get_destination_page_number(
                reversed_pages.named_destinations["Details"]
            ),
            0,
        )
        self.assertEqual(
            reversed_pages.pages[1].annotations[0].get_object()["/A"]["/D"][0],
            reversed_pages.pages[0].indirect_reference,
        )

    @unittest.skipUnless(HAS_INSPECT, "Before document preflight")
    def test_preflight_and_restrictions(self):
        from pypdf import PdfWriter
        from pypdf.generic import (
            DictionaryObject,
            NameObject,
            NumberObject,
            ArrayObject,
        )

        def fixture(key, val):
            w = PdfWriter()
            w.add_blank_page(width=150, height=100)
            w.root_object[NameObject(key)] = val
            out = io.BytesIO()
            w.write(out)
            return out.getvalue()

        form = DictionaryObject(
            {
                NameObject("/Fields"): ArrayObject(),
                NameObject("/SigFlags"): NumberObject(1),
            }
        )
        signed = fixture("/AcroForm", form)
        protected = fixture("/Perms", DictionaryObject())
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        writer.encrypt("fixture-password")
        encrypted = io.BytesIO()
        writer.write(encrypted)
        for data, blocked in (
            (signed, ["form", "signature"]),
            (protected, ["permissions"]),
            (encrypted.getvalue(), ["encryption"]),
        ):
            self.assertEqual(
                self.call("inspect", [data])["page_operations_blocked_by"], blocked
            )
            self.call("rotate", [data], pages=[], degrees=90, error=True)
            self.call("merge", [self.sample(), data], error=True)
            self.call("split", [data], pages=[1], error=True)

    @unittest.skipUnless(HAS_INSPECT, "Before export verification")
    def test_high_precision_boxes_survive_pdf_writer_serialization(self):
        from unittest.mock import patch

        from pypdf import PdfReader, PdfWriter
        from pypdf.annotations import Link
        from pypdf.generic import FloatObject

        writer = PdfWriter()
        writer.add_blank_page(width=340.157480314961, height=170.107086614173)
        writer.add_annotation(
            page_number=0,
            annotation=Link(
                rect=(1.20001468532, 2.001666666666, 25.909090909, 44.12222222222),
                url="https://example.com",
            ),
        )
        original = io.BytesIO()

        # Produce an input with more significant digits than pypdf normally emits.
        def precise(number, stream):
            stream.write(f"{float(number):.12f}".encode("ascii"))

        with patch.object(FloatObject, "write_to_stream", precise):
            writer.write(original)
        self.assertIn(b"340.157480314961", original.getvalue())
        for name, options in (
            ("split", dict(pages=[1])),
            ("rotate", dict(pages=[1], degrees=90)),
        ):
            result = self.call(name, [original.getvalue()], **options)
            page = PdfReader(io.BytesIO(result), strict=True).pages[0]
            self.assertAlmostEqual(
                page.mediabox.width, 340.157480314961, delta=0.000001
            )
            self.assertEqual(len(page.annotations), 1)

    @unittest.skipUnless(HAS_INSPECT, "Before document preflight")
    def test_preflight_reports_protection_when_aes_provider_is_unavailable(self):
        import runpy
        from unittest.mock import patch

        from pypdf.errors import DependencyError

        structure = runpy.run_path(str(ROOT / "server/structure.py"))
        with patch(
            "pypdf.PdfReader", side_effect=DependencyError("AES provider unavailable")
        ):
            info = structure["inspect_document"](b"")
            self.assertEqual(info["page_operations_blocked_by"], ["encryption"])
            with self.assertRaisesRegex(structure["Invalid"], "Encrypted"):
                structure["reader"](b"")
        with patch(
            "pypdf.PdfReader", side_effect=DependencyError("unrelated provider")
        ):
            with self.assertRaises(DependencyError):
                structure["inspect_document"](b"")

    @unittest.skipUnless(HAS_INSPECT, "Before export verification")
    def test_verify_rejects_a_corrupted_output_with_the_right_page_count(self):
        import runpy
        from unittest.mock import patch

        from pypdf import PdfWriter

        structure = runpy.run_path(str(ROOT / "server/structure.py"))
        original = self.sample()
        write = PdfWriter.write

        def corrupt(writer, stream):
            writer.pages[0].rotation = 180
            return write(writer, stream)

        with patch.object(PdfWriter, "write", corrupt):
            with self.assertRaisesRegex(structure["Invalid"], "Page 1 failed"):
                structure["compose"](
                    "rotate",
                    {"pages": [1], "degrees": 90},
                    [(original, None)],
                    io.BytesIO(),
                )

    def test_reject_invalid_inputs_and_overwrite(self):
        from pypdf import PdfWriter

        original = self.sample()
        for pages in ([], [1, 1], [3], [True]):
            self.call("split", [original], pages=pages, error=True)
        self.call("merge", [original, original], old=True, error=True)
        self.call("merge", [original, b"corrupt"], error=True)
        self.call("rotate", [original], pages=[], degrees=45, error=True)
        self.call("split", [original], pages=[1], existing=True, error=True)
        self.call(
            "create",
            title="Test",
            paper="Letter",
            blocks=[dict(kind="table", rows=[["A", "B"], ["1", "2", "3"]])],
            error=True,
        )
        writer = PdfWriter()
        writer.add_blank_page(width=120, height=120)
        writer.encrypt("locked")
        buf = io.BytesIO()
        writer.write(buf)
        self.call("split", [buf.getvalue()], pages=[1], error=True)
        if HAS_INSPECT:
            info = self.call("inspect", [buf.getvalue()])
            self.assertTrue(info["encrypted"])
            self.assertEqual(info["page_operations_blocked_by"], ["encryption"])


@unittest.skipUnless(
    HAS_INSPECT and os.environ.get("ASH_TEST_PDF_WORKER"),
    "Requires positioned OCR and the native PDF worker",
)
class NativePageTest(unittest.TestCase):
    """Use pypdf fixtures to exercise the packaged Node server, PDFium and OCR together."""

    def invoke(self, data, name, page, *, error=False, **options):
        with tempfile.TemporaryDirectory(prefix="ash-file-tool-") as directory:
            path = Path(directory) / "input"
            output = Path(directory) / "output"
            path.write_bytes(data)
            sha = hashlib.sha256(data).hexdigest()
            arguments = dict(path=str(path), expected_sha256=sha, **options)
            if page is not None:
                arguments["page"] = page
            grant = dict(version=1, output=str(output) if name == "annotate" else None)
            params = dict(name=name, arguments=arguments, _meta={"ash/file": grant})
            request = dict(jsonrpc="2.0", id=1, method="tools/call", params=params)
            response = subprocess.run(
                ["node", ROOT / "server/pdf.mjs"],
                input=(json.dumps(request) + "\n").encode(),
                env={
                    **os.environ,
                    "ASH_FILE_RUNTIME": os.environ["ASH_TEST_PDF_WORKER"],
                },
                capture_output=True,
                timeout=45,
                check=True,
            )
            self.assertEqual(path.read_bytes(), data)
            result = json.loads(response.stdout)["result"]
            text = result["content"][0]["text"]
            if error:
                self.assertTrue(result.get("isError"))
                self.assertFalse(output.exists())
                return text
            self.assertFalse(result.get("isError"), text[:300])
            value = json.loads(text)
            self.last_content = result["content"]
            if name == "annotate":
                saved = output.read_bytes()
                self.assertEqual(value["sha256"], hashlib.sha256(saved).hexdigest())
                return saved
            self.assertEqual(value["sha256"], sha)
            return value

    def test_native_render_retries_a_large_image_and_preserves_text(self):
        from base64 import b64decode
        from random import Random

        from PIL import Image
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfgen.canvas import Canvas

        # An incompressible but deterministic raster exceeds the MCP budget
        # at the default resolution. The same page must be retried at lower DPI.
        data = io.BytesIO()
        canvas = Canvas(data, pagesize=(400, 400))
        pixels = Random(123).randbytes(800 * 800 * 3)
        image = ImageReader(Image.frombytes("RGB", (800, 800), pixels))
        canvas.drawImage(image, 0, 0, 400, 400)
        canvas.drawString(20, 350, "Report")
        canvas.save()
        summary = self.invoke(data.getvalue(), "read", 1, render=True)
        self.assertEqual(summary["text"].strip(), "Report")
        self.assertEqual(summary["ocr_hint"], "sparse_text_over_image")
        text, png = self.last_content
        self.assertEqual(png["mimeType"], "image/png")
        self.assertLess(len(text["text"].encode()) + len(png["data"]), 1024 * 1024)
        with Image.open(io.BytesIO(b64decode(png["data"], validate=True))) as saved:
            self.assertIn(saved.width, (1024, 640, 384, 256))
            self.assertEqual(saved.width, saved.height)
            saved.verify()
        self.invoke(data.getvalue(), "read", 1, render=False)
        self.assertEqual(len(self.last_content), 1)

    def test_sparse_header_does_not_hide_large_images_during_native_search(self):
        from PIL import Image
        from pypdf import PdfReader, PdfWriter
        from pypdf.generic import RectangleObject
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfgen.canvas import Canvas

        buf = io.BytesIO()
        canvas = Canvas(buf, pagesize=(300, 400))
        image = ImageReader(Image.new("RGB", (8, 8), "gray"))
        for number, rects in enumerate(
            (
                [(0, 0, 300, 350)],
                [(10, 10, 24, 24)],
                [(0, 0, 300, 110)] * 4,
                [(0, 0, 150, 330), (150, 0, 150, 330)],
                [(260, 0, 300, 350)],
                [(40, 30, 220, 270)],
                [(0, 0, 300, 350)],
                [(0, 0, 300, 350)],
                [(0, 0, 300, 350)],
            ),
            start=1,
        ):
            for rect in rects:
                canvas.drawImage(image, *rect)
            canvas.drawString(60, 360, "Header")
            if number == 7:
                for y in range(20, 340, 20):
                    canvas.drawString(20, y, "A fully searchable page")
            if number in (8, 9):
                hidden = canvas.beginText(20, 150 if number == 8 else 385)
                hidden.setTextRenderMode(3)
                hidden.textOut("Searchable")
                canvas.drawText(hidden)
            canvas.showPage()
        canvas.save()
        pdf = PdfWriter(clone_from=PdfReader(buf))
        pdf.pages[5].cropbox = RectangleObject([40, 30, 260, 370])
        pdf.pages[5].rotation = 90
        out = io.BytesIO()
        pdf.write(out)
        data = out.getvalue()
        result = self.invoke(
            data,
            "search",
            None,
            query="Header",
            match_case=True,
            whole_word=True,
            cursor=None,
        )
        self.assertEqual([m["page"] for m in result["matches"]], list(range(1, 10)))
        self.assertEqual(result["empty_pages"], [])
        self.assertEqual(result["sparse_image_pages"], [1, 4, 6, 9])
        for page in range(1, 10):
            read = self.invoke(data, "read", page, render=page == 6)
            self.assertEqual(
                read["ocr_hint"],
                "sparse_text_over_image" if page in (1, 4, 6, 9) else None,
            )

    def test_positioned_ocr_cites_displayed_pixels_at_every_rotation(self):
        scan = rotated_scan()
        for page in range(1, 5):
            result = self.invoke(scan, "ocr", page, language="chi_sim+eng")
            word = next(w for w in result["words"] if w["text"] == "2026")
            self.assertEqual(result["page"], page)
            self.assertTrue(
                word["citation"].startswith(
                    f"#page={page}&sha256={result['sha256']}&rect="
                )
            )
            for key, expected in (
                ("x", 1077),
                ("y", 483),
                ("width", 283),
                ("height", 97),
            ):
                scale = result["width" if key in ("x", "width") else "height"]
                self.assertAlmostEqual(word["bounds"][key] * scale, expected, delta=15)

    def test_native_annotation_retains_bookmarks_attachments_and_metadata(self):
        from pypdf import PdfReader, PdfWriter
        from pypdf.annotations import Link

        writer = PdfWriter()
        writer.add_blank_page(width=300, height=400)
        writer.add_blank_page(width=400, height=300)
        writer.add_annotation(0, Link(rect=(5, 5, 50, 30), target_page_index=1))
        parent = writer.add_outline_item(title="Report", page_number=0)
        writer.add_outline_item(title="Appendix", page_number=1, parent=parent)
        writer.add_attachment("appendix.txt", b"Supplement")
        writer.add_metadata({"/Title": "Review copy"})
        buf = io.BytesIO()
        writer.write(buf)
        bounds = dict(x=0.1, y=0.2, width=0.2, height=0.2)
        edit = dict(kind="note", bounds=bounds, contents="Review")
        data = self.invoke(buf.getvalue(), "annotate", 1, edit=edit)
        saved = PdfReader(io.BytesIO(data), strict=True)
        self.assertEqual(saved.metadata.title, "Review copy")
        self.assertEqual(saved.attachments["appendix.txt"], [b"Supplement"])
        self.assertEqual(saved.get_destination_page_number(saved.outline[1][0]), 1)
        annotations = [a.get_object() for a in saved.pages[0].annotations]
        self.assertIn("Review", [a.get("/Contents") for a in annotations])
        link = next(a for a in annotations if a["/Subtype"] == "/Link")
        self.assertEqual(link["/Dest"][0], saved.pages[1].indirect_reference)

        index = next(
            i for i, a in enumerate(annotations) if a.get("/Contents") == "Review"
        )
        for change in (
            dict(kind="update", index=index, contents="Approved"),
            dict(kind="highlight", bounds=bounds, contents="Important"),
            dict(kind="delete", index=index),
        ):
            data = self.invoke(data, "annotate", 1, edit=change)
            saved = PdfReader(io.BytesIO(data), strict=True)
            self.assertEqual(saved.attachments["appendix.txt"], [b"Supplement"])
            self.assertEqual(saved.get_destination_page_number(saved.outline[1][0]), 1)
            annotations = [a.get_object() for a in saved.pages[0].annotations]
            contents = {a.get("/Contents") for a in annotations}
            self.assertNotIn("Review", contents)
            self.assertEqual("Approved" in contents, change["kind"] != "delete")
            self.assertEqual("Important" in contents, change["kind"] != "update")
            self.assertEqual(sum(a["/Subtype"] == "/Link" for a in annotations), 1)

    def test_readable_protected_pdf_still_rejects_edits(self):
        from pypdf import PdfWriter

        writer = PdfWriter()
        writer.add_blank_page(width=300, height=400)
        writer.encrypt(user_password="", owner_password="fixture")
        buf = io.BytesIO()
        writer.write(buf)
        data = buf.getvalue()
        page = self.invoke(data, "read", 1, render=False)
        self.assertEqual(page["annotation_restriction"], "protected")
        bounds = dict(x=0.1, y=0.2, width=0.2, height=0.2)
        edit = dict(kind="note", bounds=bounds, contents="Review")
        self.assertIn(
            "Protected", self.invoke(data, "annotate", 1, edit=edit, error=True)
        )


if __name__ == "__main__":
    unittest.main()
