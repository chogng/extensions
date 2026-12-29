import sys
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from xml.etree.ElementTree import fromstring

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


FEED = """<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
<entry><id>http://arxiv.org/abs/1706.03762v1</id><title>Sample</title>
<author><name>Jane Wu</name></author><category term="cs.LG"/><published>2017-06-12T00:00:00Z</published>
<arxiv:doi>10.1234/test</arxiv:doi><summary>{}</summary></entry></feed>"""


class Arxiv(shared.LiteraturePlugin):
    names = ["search_preprints", "get_preprint"]

    @unittest.skipUnless(shared.ROOT.name in ("0.2.0", "0.3.0"), "Cursor support starts in 0.2.0")
    def test_total_and_next(self):
        feed = fromstring(FEED.format("Example"))
        feed.append(fromstring('<totalResults xmlns="http://a9.com/-/spec/opensearch/1.1/">3</totalResults>'))
        self.get.return_value = feed
        data = self.call("search_preprints", query="model", limit=1, cursor="1")
        self.assertEqual((data["total"], data["next_cursor"]), (3, "2"))
        self.assertEqual(self.params()["start"], ["1"])
        self.assertNotIn("next_cursor", self.call("search_preprints", query="model", limit=1, cursor="2"))

    def test_field_syntax_and_plain_queries(self):
        self.get.return_value = fromstring(FEED.format("A" * 3001))
        row, = self.call("search_preprints", query="ti:graph AND cat:cs.LG", sort="submittedDate", limit=1)["records"]
        params = parse_qs(urlsplit(self.get.call_args.args[0]).query)
        self.assertEqual(params["search_query"], ["ti:graph AND cat:cs.LG"])
        self.assertEqual(params["sortBy"], ["submittedDate"])
        self.assertEqual(row["categories"], ["cs.LG"])
        self.assertEqual((row["type"], row["doi"], row["submitted"]), ("preprint", "10.1234/test", "2017-06-12"))
        self.assertTrue(row["abstract_truncated"])
        self.assertEqual(len(row["abstract"]), 3000)
        self.call("search_preprints", query="attention")
        self.assertIn("search_query=all%3Aattention", self.get.call_args.args[0])

    def test_specific_paper_and_version(self):
        self.get.return_value = fromstring(FEED.format("Abstract"))
        row, = self.call("get_preprint", arxiv_id="https://arxiv.org/pdf/1706.03762v1.pdf")["records"]
        self.get.assert_called_once_with("/api/query?id_list=1706.03762v1", xml=True)
        self.assertEqual(row["url"], "https://arxiv.org/abs/1706.03762v1")
        self.call("get_preprint", arxiv_id="arXiv:1706.03762")
        self.call("get_preprint", arxiv_id="1706.03762v2", error=True)
        self.get.return_value = fromstring(FEED.format("").replace("1706.03762", "hep-th/9901001"))
        self.call("get_preprint", arxiv_id="hep-th/9901001")

    def test_invalid_requests_and_feeds(self):
        self.call("get_preprint", arxiv_id="https://example.org/1706.03762", error=True)
        self.call("search_preprints", query="test", sort="views", error=True)
        self.get.assert_not_called()
        for data in ["<html/>", FEED.format("").replace("Sample", "Error")]:
            self.get.return_value = fromstring(data)
            self.call("search_preprints", query="test", error=True)

    @unittest.skipUnless(shared.ROOT.name == "0.3.0", "Added in 0.3.0")
    def test_batch_respects_versions_and_reports_missing_ids(self):
        self.get.return_value = fromstring(FEED.format("Example"))
        data = self.call("get_preprint", arxiv_id="1706.03762,hep-th/9901001")
        self.assertEqual(self.params()["id_list"], ["1706.03762,hep-th/9901001"])
        self.assertEqual(data["missing_ids"], ["hep-th/9901001"])
        self.call("get_preprint", arxiv_id="1706.03762v2,hep-th/9901001", error=True)


if __name__ == "__main__":
    unittest.main()
