import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class Pride(shared.LiteraturePlugin):
    names = ["search_datasets", "get_dataset"]
    project = {"title": "Protein study", "accession": "PXD000001", "doi": "10.6019/PXD000001",
               "organisms": [{"name": "Mouse"}], "references": [{"doi": "10.1234/a", "pubmedID": 23692960}],
               "sampleProcessingProtocol": "filtered", "labPIs": [{"email": "never@example.org"}]}

    def test_pagination_and_search_labels(self):
        self.get.return_value = ([{**self.project, "organisms": ["Mouse", "Mouse"], "references": ["a paper"]}],
                                 {"total_records": "4"})
        result = self.call("search_datasets", query="a & b", limit=1, cursor="2")
        self.assertEqual(self.params(), {"keyword": ["a & b"], "pageSize": ["1"], "page": ["2"]})
        self.assertEqual(result["next_cursor"], "3")
        self.assertEqual(result["records"][0]["organisms"], ["Mouse"])
        self.assertNotIn("publications", result["records"][0])

    def test_detail_and_references(self):
        self.get.return_value = self.project
        row, = self.call("get_dataset", accession="pxd000001")["records"]
        self.assertEqual(row["organisms"], ["Mouse"])
        self.assertEqual(row["dataset_doi"], "10.6019/PXD000001")
        self.assertEqual(row["publications"][0]["pmid"], "23692960")
        self.assertEqual(row["publications"][0]["doi"], "10.1234/a")
        self.assertNotIn("never@", str(row))
        self.assertNotIn("filtered", str(row))
        self.call("get_dataset", accession="PXD000002", error=True)

    def test_invalid_or_missing(self):
        self.call("get_dataset", accession="PXD123", error=True)
        self.call("search_datasets", query="protein", cursor="1", limit=2, error=True)
        self.get.assert_not_called()
        self.get.return_value = ([], {"total_records": "0"})
        self.assertEqual(self.call("search_datasets", query="missing")["total"], 0)


if __name__ == "__main__":
    unittest.main()
