import sys
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class Crossref(shared.LiteraturePlugin):
    names = ["search_papers", "lookup_doi"]

    @unittest.skipUnless(shared.ROOT.name == "0.2.0", "Cursor support starts in 0.2.0")
    def test_continue_relevance_order_with_service_cursor(self):
        self.get.return_value = {"message": {"items": [{"DOI": "10.1234/A"}], "next-cursor": "token+/=",
                                             "total-results": 5}}
        first = self.call("search_papers", query="sample", limit=1)
        self.assertEqual(self.params()["sort"], ["score"])
        self.assertEqual(self.params()["cursor"], ["*"])
        self.get.return_value = {"message": {"items": [], "next-cursor": "unused", "total-results": 5}}
        last = self.call("search_papers", query="sample", limit=1, cursor=first["next_cursor"])
        self.assertEqual(self.params()["cursor"], ["token+/="])
        self.assertNotIn("next_cursor", last)

    @unittest.skipUnless(shared.ROOT.name == "0.2.0", "Cursor support starts in 0.2.0")
    def test_reranked_pages_and_stalled_cursor(self):
        def page(token, names):
            return {"message": {"items": [{"DOI": "10.1234/" + n} for n in names],
                                "next-cursor": token, "total-results": 50}}

        self.get.side_effect = [page("one", "AB"), page("two", "bc"), page("three", "Ca"),
                                page("three", "DD")]
        query = {"query": "test", "limit": 2}
        first = self.call("search_papers", **query)
        second = self.call("search_papers", **query, cursor=first["next_cursor"])
        self.assertEqual([r["doi"] for r in second["records"]], ["10.1234/c"])
        last = self.call("search_papers", **query, cursor=second["next_cursor"])
        self.assertEqual([r["doi"] for r in last["records"]], ["10.1234/D"])
        self.assertEqual(self.params()["cursor"], ["three"])
        self.assertNotIn("next_cursor", last)
        self.call("search_papers", **query, cursor="malformed", error=True)
        self.assertEqual(self.get.call_count, 4)

    def test_bibliographic_search(self):
        item = {"DOI": "10.1234/A", "title": ["A  study"], "published": {"date-parts": [[2025]]},
                "container-title": ["Journal"], "author": [{"name": "Consortium"},
                {"given": "Jane", "family": "Wu"}] + [{"family": "Lee"}] * 7}
        self.get.return_value = {"message": {"items": [item, item]}}
        result = self.call("search_papers", query="a & b", limit=1)
        params = parse_qs(urlsplit(self.get.call_args.args[0]).query)
        self.assertEqual(params["query.bibliographic"], ["a & b"])
        self.assertEqual(params["rows"], ["1"])
        row, = result["records"]
        self.assertEqual((row["title"], row["year"], row["venue"]), ("A study", 2025, "Journal"))
        self.assertEqual(row["authors"][:2], ["Consortium", "Jane Wu"])
        self.assertTrue(row["authors_truncated"])
        self.assertEqual(len(row["authors"]), 8)

    def test_doi_and_update_direction(self):
        item = {"DOI": "10.1234/a(b)", "update-to": [{"DOI": "10.1234/b", "type": "retraction"}]}
        self.get.return_value = {"message": item}
        row, = self.call("lookup_doi", doi="https://doi.org/10.1234/A%28b%29")["records"]
        self.get.assert_called_once_with("/works/10.1234%2FA%28b%29")
        self.assertEqual(row["update-to"], [{"doi": "10.1234/b", "type": "retraction"}])
        self.assertNotIn("updated-by", row)
        self.assertIn("different DOI", self.call("lookup_doi", doi="doi:10.1234/b", error=True))

    def test_invalid_input_and_malformed_results(self):
        for doi in ["not a DOI", "10.1234/../a", "https://doi.org/10.1234/a%0Ab"]:
            self.call("lookup_doi", doi=doi, error=True)
        self.get.assert_not_called()
        self.get.return_value = {"message": {}}
        self.assertIn("Unexpected response", self.call("search_papers", query="q", error=True))


if __name__ == "__main__":
    unittest.main()
