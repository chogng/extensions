import sys
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class Crossref(shared.LiteraturePlugin):
    names = ["search_papers", "lookup_doi"]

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
