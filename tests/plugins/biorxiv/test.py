import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class Preprints(shared.LiteraturePlugin):
    names = ["search_preprints", "get_preprint"]
    other_hosts = ["www.ebi.ac.uk"]
    doi = "10.64898/2026.01.01.000001"
    entry = {"source": "PPR", "bookOrReportDetails": {"publisher": "medRxiv"}, "doi": doi,
             "title": "Walking", "authorList": {"author": [{"fullName": "Lee"}]}, "abstractText": "x" * 900}
    version = {"server": "medRxiv", "doi": doi, "version": "1", "title": "Walk", "authors": "Lee; Wu",
               "published": "NA"}

    def setUp(self):
        super().setUp()
        self.search = self.enter_mock(patch.object(self.module.index, "get"))
        self.assertEqual(self.module.index.host, self.other_hosts[0])

    def test_scoped_search_and_cursor(self):
        self.search.return_value = {"resultList": {"result": [self.entry]}, "hitCount": 9, "nextCursorMark": "a+b/c="}
        args = {"query": "walk & rest", "archive": "medrxiv", "limit": 1}
        first = self.call("search_preprints", **args)
        row, = first["records"]
        self.assertEqual(row["authors"], ["Lee"])
        self.assertEqual(row["archive"], "medrxiv")
        self.assertTrue(row["abstract_truncated"])
        self.assertIn('PUBLISHER:"medRxiv"', self.params(self.search.call_args)["query"][0])
        self.call("search_preprints", cursor=first["next_cursor"], **args)
        self.assertEqual(self.params(self.search.call_args)["cursorMark"], ["a+b/c="])
        self.call("search_preprints", query="walk", archive="biorxiv", error=True)
        self.get.assert_not_called()

    def test_archive_and_version(self):
        missing = {"messages": [{"status": "no posts found"}], "collection": []}
        latest = {**self.version, "version": "2", "published": "10.1234/article"}
        found = {"messages": [{"status": "ok"}], "collection": [latest, self.version]}
        self.get.side_effect = [missing, found, found, found]
        row, = self.call("get_preprint", doi="https://doi.org/" + self.doi)["records"]
        self.assertEqual(row["published_doi"], "10.1234/article")
        self.assertEqual(row["available_versions"], [1, 2])
        self.assertEqual(row["authors"], ["Lee", "Wu"])
        self.assertEqual(row["url"], f"https://www.medrxiv.org/content/{self.doi}v2")
        args = {"archive": "medrxiv", "doi": self.doi}
        older, = self.call("get_preprint", **args, version=1)["records"]
        self.assertIsNone(older["published_doi"])
        self.call("get_preprint", **args, version=3, error=True)
        self.search.assert_not_called()

    def test_bad_doi_and_response(self):
        self.call("get_preprint", doi="10.1101/../details", error=True)
        self.call("search_preprints", query="test", archive="other", error=True)
        self.get.assert_not_called()
        self.search.assert_not_called()
        self.get.return_value = {"messages": [{"status": "ok"}], "collection": [self.version]}
        self.call("get_preprint", doi="10.1101/123456", archive="medrxiv", error=True)


if __name__ == "__main__":
    unittest.main()
