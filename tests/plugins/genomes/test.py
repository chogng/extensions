import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class Genomes(shared.LiteraturePlugin):
    names = ["gene_annotation", "variant_consequences", "region_features", "reference_sequence"]

    def test_region_cap_and_field_projection(self):
        for region in ("11:200-1", "11:1-100001", "../a", "11:0-1"):
            self.call("region_features", region=region, feature="gene", error=True)
        self.get.assert_not_called()
        self.get.return_value = [{"id": "one", "description": "first", "unrelated": "extra"}, {"id": "two"}]
        data = self.call("region_features", region="11:1-10", feature="gene", limit=1)
        self.assertEqual(data["records"], [{"id": "one", "description": "first"}])
        self.assertEqual(data["next_cursor"], "1")


if __name__ == "__main__":
    unittest.main()
