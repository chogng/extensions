import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class Cellguide(shared.LiteraturePlugin):
    names = ["search_cell_types", "get_cell_type", "marker_genes"]

    def test_rank_exact_match_and_cache_snapshot(self):
        items = {"CL:0000001": {"id": "CL:0000001", "name": "A cell"},
                 "CL:0000002": {"id": "CL:0000002", "name": "B cell", "synonyms": ["B"]}}
        self.addCleanup(self.module.snapshot.cache_clear)
        self.addCleanup(self.module.index.cache_clear)
        self.get.side_effect = ["1712345600", items]
        self.assertEqual(self.call("search_cell_types", query="B")["records"][0]["name"], "B cell")
        data = self.call("search_cell_types", query="cell", limit=1)
        self.assertEqual(data["next_cursor"], "1")
        self.assertEqual(self.get.call_count, 2)

    def test_reject_snapshot_path(self):
        self.get.return_value = "../other"
        self.call("search_cell_types", query="cell", error=True)
        self.get.assert_called_once()


if __name__ == "__main__":
    unittest.main()
