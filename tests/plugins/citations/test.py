import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.dom.minidom import parseString

VERSION = sys.argv.pop(1) if len(sys.argv) > 1 else "0.1.1"
ROOT = Path(__file__).resolve().parents[3] / "src/plugins/citations" / VERSION
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
META = dict(authors="Chen, L.", label="Chen", year="2025", title="A & B", doi="10.1234/example")


def document(path):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", f'<w:document xmlns:w="{W}"><w:body><w:p><w:r><w:t>段落</w:t></w:r><w:r><w:t>一</w:t></w:r></w:p><w:p><w:r><w:t>段落二</w:t></w:r></w:p><w:sectPr/></w:body></w:document>')


def rpc(method, **params):
    message = dict(jsonrpc="2.0", id=1, method=method, params=params)
    command = json.loads((ROOT / "mcp.json").read_text())["mcpServers"]["citations"]["command"]
    reply = subprocess.check_output([sys.executable, command], cwd=ROOT, input=json.dumps(message) + "\n", text=True)
    return json.loads(reply)["result"]


def call(name, **args):
    result = rpc("tools/call", name=name, arguments=args)
    value = result["content"][0]["text"]
    if result["isError"]:
        raise ValueError(value)
    return json.loads(value)


def cite(path, passage):
    target = dict(path=str(path), passage=passage, heading="参考文献")
    version = call("inspect_docx", **target)["sha256"]
    return call("insert_citation", **target, expected_sha256=version, **META)


class Citations(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "draft.docx"
        document(self.path)

    def test_discovery(self):
        info = rpc("initialize")["serverInfo"]
        self.assertEqual(info["name"], "citations")
        self.assertEqual(info["version"], VERSION)
        self.assertEqual({tool["name"] for tool in rpc("tools/list")["tools"]},
                         {"inspect_docx", "insert_citation", "format_reference"})
        self.assertEqual(call("format_reference", **META)["citation"], "(Chen, 2025)")

    def test_bound_document_batch(self):
        result = call("format_reference", **META, anchor="段落一", list_state="new", heading="参考文献")
        self.assertEqual(result["edits"], [
            {"type": "replace", "old": "段落一", "text": "段落一 (Chen, 2025)"},
            {"type": "append", "text": "\n参考文献\n" + result["entry"]},
        ])
        listed = call("format_reference", **META, anchor="段落二", list_state="listed")
        self.assertEqual(len(listed["edits"]), 1)

    def test_round_trip(self):
        original = self.path.read_bytes()
        first = cite(self.path, "段落一")
        second = cite(first["path"], "段落二")
        self.assertFalse(second["added_entry"])
        self.assertEqual(original, self.path.read_bytes())
        with zipfile.ZipFile(second["path"]) as z:
            doc = parseString(z.read("word/document.xml"))
            text = "".join(t.firstChild.data for t in doc.getElementsByTagNameNS(W, "t"))
            self.assertEqual(text.count("(Chen, 2025)"), 2)
            self.assertEqual(text.count("A & B"), 1)
            self.assertEqual(text.count("参考文献"), 1)
            self.assertEqual(doc.getElementsByTagNameNS(W, "body")[0].lastChild.localName, "sectPr")
        with self.assertRaisesRegex(ValueError, "already present"):
            cite(first["path"], "段落一")

    def test_guards(self):
        with self.assertRaisesRegex(ValueError, "exactly one"):
            cite(self.path, "段落")
        with self.assertRaisesRegex(ValueError, "changed"):
            call("insert_citation", path=str(self.path), passage="段落一", expected_sha256="0"*64, **META)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])


if __name__ == "__main__":
    unittest.main()
