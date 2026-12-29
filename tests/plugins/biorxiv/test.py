import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


HAS_ARCHIVE_TOOLS = shared.ROOT.name in {"0.2.0", "0.2.1"}


class Preprints(shared.LiteraturePlugin):
    names = ["search_preprints", "get_preprint"]
    other_hosts = ["www.ebi.ac.uk"]
    if HAS_ARCHIVE_TOOLS:
        names = names + ["browse_preprints", "list_categories", "archive_statistics"]
        other_hosts = ["www.ebi.ac.uk", "api.medrxiv.org", "api.openalex.org"]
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

    @unittest.skipUnless(shared.ROOT.name == "0.2.1", "Added in 0.2.1")
    def test_changing_scores_do_not_repeat_a_doi_or_expose_history(self):
        def result(token, doi):
            return {"hitCount": 10, "resultList": {"result": [{**self.entry, "doi": doi}]},
                    "nextCursorMark": token}

        self.search.side_effect = [result("a+b/c=", "10.64898/ABC"),
                                   result("b2", "10.64898/abc"), result("c3", self.doi)]
        query = {"query": "walking", "limit": 1, "archive": "medrxiv"}
        first = self.call("search_preprints", **query)
        second = self.call("search_preprints", cursor=first["next_cursor"], **query)
        self.assertEqual([r["doi"] for r in second["records"]], [self.doi])
        self.assertEqual([self.params(c)["cursorMark"][0] for c in self.search.call_args_list],
                         ["*", "a+b/c=", "b2"])
        self.assertNotIn(self.doi, second["next_cursor"])
        self.assertLessEqual(len(second["next_cursor"]), self.protocol.CURSOR["maxLength"])

    @unittest.skipUnless(shared.ROOT.name == "0.2.1", "Added in 0.2.1")
    def test_fully_overlapping_pages_bound_requests_and_keep_progress(self):
        self.search.side_effect = [
            {"hitCount": 20, "resultList": {"result": [self.entry]}, "nextCursorMark": c}
            for c in ["one", "two", "three", "three"]]
        args = {"query": "study", "limit": 1}
        first = self.call("search_preprints", cursor="legacy", **args)
        self.assertEqual(self.params(self.search.call_args)["cursorMark"], ["legacy"])
        overlap = self.call("search_preprints", cursor=first["next_cursor"], **args)
        self.assertEqual(overlap["records"], [])
        self.assertEqual(self.search.call_count, 3)
        last = self.call("search_preprints", cursor=overlap["next_cursor"], **args)
        self.assertEqual(self.params(self.search.call_args)["cursorMark"], ["three"])
        self.assertNotIn("next_cursor", last)

    @unittest.skipUnless(shared.ROOT.name == "0.2.1", "Added in 0.2.1")
    def test_partial_overlap_and_bounded_history(self):
        def page(start):
            rows = [{**self.entry, "doi": "10.1101/" + str(i)} for i in range(start, start + 10)]
            return {"hitCount": 99, "resultList": {"result": rows}, "nextCursorMark": str(start + 10)}

        self.search.side_effect = [page(0), page(9), page(19)]
        query = {"query": "study", "limit": 10}
        first = self.call("search_preprints", **query)
        second = self.call("search_preprints", cursor=first["next_cursor"], **query)
        self.assertEqual(len(second["records"]), 9)
        self.assertEqual(second["records"][0]["doi"], "10.1101/10")
        third = self.call("search_preprints", cursor=second["next_cursor"], **query)
        self.assertEqual(len(third["next_cursor"].split(":")[1].split(".")), 20)
        self.assertEqual(self.search.call_count, 3)

    @unittest.skipUnless(shared.ROOT.name == "0.2.1", "Added in 0.2.1")
    def test_malformed_client_cursor_never_reaches_a_provider(self):
        for value in ("ep:", "ep:invalid:cursor", "ep:" + "a" * 16 + ":", "ep:" + "b" * 16 + ":x:y"):
            self.call("search_preprints", query="study", cursor=value, error=True)
        self.search.assert_not_called()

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

    @unittest.skipUnless(HAS_ARCHIVE_TOOLS, "Added in 0.2.0")
    def test_published_preserves_preprint_and_journal_dois_for_both_archive_schemas(self):
        for archive in ("biorxiv", "medrxiv"):
            for field in ("preprint_doi", "biorxiv_doi"):
                with self.subTest(archive=archive, field=field):
                    item = {field: self.doi, "preprint_title": "Walking", "published_doi": "10.1234/article"}
                    self.get.return_value = {"messages": [{"status": "ok", "total": "1"}], "collection": [item]}
                    data = self.call("browse_preprints", view="published", archive=archive,
                                     start="2025-01-01", end="2025-01-02")
                    row, = data["records"]
                    self.assertEqual(row["doi"], self.doi)
                    self.assertEqual(row["published_doi"], "10.1234/article")
                    self.assertEqual(row["archive"], archive)
                    self.assertEqual(row["title"], "Walking")

    @unittest.skipUnless(HAS_ARCHIVE_TOOLS, "Added in 0.2.0")
    def test_subject_directories_are_local_and_archive_specific(self):
        for archive in ("biorxiv", "medrxiv"):
            data = self.call("list_categories", archive=archive)
            self.assertTrue(data["directory_snapshot"])
            self.assertTrue(data["records"])
            for item in data["records"]:
                self.assertTrue(item["category"])
                self.assertTrue(item["url"].startswith(f"https://www.{archive}.org/collection/"))
        self.get.assert_not_called()

    @unittest.skipUnless(HAS_ARCHIVE_TOOLS, "Added in 0.2.0")
    def test_archive_fallback_stays_on_its_index_and_filters_the_source(self):
        self.search.side_effect = self.protocol.ServiceUnavailable("unavailable")
        item = {"primary_location": {"source": {"id": "https://openalex.org/S3005729997"}},
                "id": "https://openalex.org/W1", "doi": "https://doi.org/" + self.doi}
        response = {"results": [item], "meta": {"count": 5, "next_cursor": "a+b/c="}}
        query = {"query": "walking", "archive": "medrxiv", "limit": 1}
        with patch.object(self.module.openalex, "get", return_value=response) as api:
            first = self.call("search_preprints", **query)
            self.assertEqual((first["source"], first["records"][0]["archive"]), ("OpenAlex", "medrxiv"))
            self.assertEqual(api.call_args.kwargs["params"]["filter"], "primary_location.source.id:S3005729997")
            self.call("search_preprints", cursor=first["next_cursor"], **query)
            self.assertEqual(api.call_args.kwargs["params"]["cursor"], "a+b/c=")
            self.search.assert_called_once()
            self.call("search_preprints", query="walking", archive="biorxiv", index="openalex", error=True)

    @unittest.skipUnless(HAS_ARCHIVE_TOOLS, "Added in 0.2.0")
    def test_fixed_index_limits_and_europe_cursors_never_switch(self):
        with patch.object(self.module.openalex, "get") as api:
            self.search.side_effect = self.protocol.ServiceUnavailable("unavailable")
            self.call("search_preprints", query="study", cursor="old", error=True)
            self.call("search_preprints", query="study", index="europe_pmc", error=True)
            self.search.side_effect = ValueError("rate limit")
            self.call("search_preprints", query="study", error=True)
            api.assert_not_called()


if __name__ == "__main__":
    unittest.main()
