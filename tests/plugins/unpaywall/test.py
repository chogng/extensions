import sys
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class Unpaywall(shared.LiteraturePlugin):
    names = ["find_open_access"]
    email = "reader+test@example.org"

    def test_best_first_unique_and_web_links_only(self):
        best = {"url_for_pdf": "https://example.org/a.pdf", "license": "cc-by", "version": "publishedVersion"}
        self.get.return_value = {"doi": "10.1234/a", "is_oa": True, "best_oa_location": best,
                                 "oa_locations": [{"url": "https://example.org/article"}, best,
                                                  {"url": "file:///a"}, {"url_for_pdf": "javascript:alert()"},
                                                  {"url": "https://user@example.org"}]}
        result = self.call("find_open_access", doi="doi:10.1234/A", email=self.email)
        request = urlsplit(self.get.call_args.args[0])
        self.assertEqual(request.path, "/v2/10.1234/A")
        self.assertEqual(parse_qs(request.query), {"email": [self.email]})
        first, second = result["locations"]
        self.assertEqual((first["pdf_url"], first["license"]), ("https://example.org/a.pdf", "cc-by"))
        self.assertEqual(second["url"], "https://example.org/article")
        self.assertNotIn(self.email, str(result))

    def test_requires_valid_contact_and_doi(self):
        self.call("find_open_access", doi="10.1234/a", error=True)
        self.call("find_open_access", doi="10.1234/a", email="unknown", error=True)
        self.call("find_open_access", doi="invalid", email=self.email, error=True)
        self.get.assert_not_called()

    def test_closed_and_mismatched(self):
        self.get.return_value = {"doi": "10.1234/a", "is_oa": False, "oa_status": "closed"}
        result = self.call("find_open_access", doi="10.1234/a", email=self.email)
        self.assertFalse(result["is_oa"])
        self.assertEqual(result["locations"], [])
        self.call("find_open_access", doi="10.1234/b", email=self.email, error=True)


if __name__ == "__main__":
    unittest.main()
