import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class StructuresInteractions(shared.LiteraturePlugin):
    names = ["search_maps", "map_entries", "search_complexes", "get_complexes", "search_intact", "get_interaction", "predicted_structures"]
    primary_client = "ebi"
    other_hosts = ["alphafold.ebi.ac.uk"]

    def test_network_projections(self):
        self.get.return_value = {"data": {"content": [{"acA": "a", "acB": "b", "moleculeA": "A", "moleculeB": "B"},
                                                      {"acA": "b", "acB": "a"}], "totalElements": 8}}
        result = self.call("search_intact", query="gene", view="network", limit=2)
        self.assertCountEqual([n["accession"] for n in result["nodes"]], ["a", "b"])
        self.assertEqual({n["accession"]: n["name"] for n in result["nodes"]}, {"a": "A", "b": "B"})
        self.assertEqual(result["next_cursor"], "2")
        self.assertEqual(len(result["records"]), 2)

    def test_interval_is_inclusive(self):
        model = {"uniprotStart": 3, "uniprotEnd": 10, "sequence": "omitted"}
        with patch.object(self.module.afdb, "get", return_value=[model]):
            for start, expected in ((3, True), (2, False)):
                row = self.call("predicted_structures", uniprot="P69905", start=start, end=10)["records"][0]
                self.assertEqual(row["covers_interval"], expected)
                self.assertNotIn("sequence", row)


if __name__ == "__main__":
    unittest.main()
