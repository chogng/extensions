import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class Geo(shared.LiteraturePlugin):
    names = ["search_datasets", "get_dataset"]
    series = {"uid": "123", "entrytype": "GSE", "accession": "GSE100", "title": "Expression",
              "n_samples": "4", "gpl": "12; 28", "pdat": "2002/11/25", "pubmedids": ["12524544"],
              "samples": [{"title": "filtered"}]}

    def test_batch_and_relevance_order(self):
        self.get.side_effect = [
            {"esearchresult": {"idlist": ["456", "123"], "count": "5"}},
            {"result": {"123": self.series, "456": {**self.series, "uid": "456", "accession": "GSE22"}}}]
        data = self.call("search_datasets", query="exercise", cursor="2", limit=2)
        search, summary = self.get.call_args_list
        self.assertEqual(self.params(search)["term"], ["(exercise) AND gse[ETYP]"])
        self.assertEqual(self.params(search)["retstart"], ["2"])
        self.assertEqual(self.params(summary)["id"], ["456,123"])
        self.assertEqual(data["next_cursor"], "4")
        first, second = data["records"]
        self.assertEqual(first["accession"], "GSE22")
        self.assertEqual(second["sample_count"], 4)
        self.assertEqual(second["pmids"], ["12524544"])
        self.assertEqual(second["platforms"], ["GPL12", "GPL28"])
        self.assertNotIn("samples", second)

    def test_detail_checks_accession_and_record_type(self):
        self.call("get_dataset", accession="GSM123", error=True)
        self.get.assert_not_called()
        self.get.side_effect = [{"esearchresult": {"idlist": ["123"]}}, {"result": {"123": self.series}}] * 2
        row, = self.call("get_dataset", accession="gse100")["records"]
        self.assertEqual(row["published"], "2002-11-25")
        self.assertEqual(self.params(self.get.call_args_list[0])["term"], ["(GSE100[ACCN]) AND gse[ETYP]"])
        self.call("get_dataset", accession="GSE101", error=True)

    def test_empty_and_invalid_queries_do_not_fetch(self):
        self.get.side_effect = [{"esearchresult": {"idlist": [], "count": "0"}},
                                {"esearchresult": {"errorlist": {"fieldsnotfound": ["invalid"]}}},
                                {"esearchresult": {"idlist": ["123,456"]}}]
        self.assertEqual(self.call("search_datasets", query="nothing")["records"], [])
        self.call("search_datasets", query="bad[invalid]", error=True)
        self.call("search_datasets", query="query", error=True)
        self.assertEqual(self.get.call_count, 3)

    @unittest.skipUnless(shared.ROOT.name == "0.2.0", "Added in 0.2.0")
    def test_lookup_queries_only_series_and_reports_missing_ids(self):
        self.get.side_effect = [{"esearchresult": {"idlist": ["123"]}}, {"result": {"123": self.series}}]
        result = self.call("get_dataset", accession="GSE22,GSE100")
        self.assertEqual(self.params(self.get.call_args_list[0])["term"],
                         ["(GSE22[ACCN] OR GSE100[ACCN]) AND gse[ETYP]"])
        self.assertEqual([item["accession"] for item in result["records"]], ["GSE100"])
        self.assertEqual(result["missing_ids"], ["GSE22"])


if __name__ == "__main__":
    unittest.main()
