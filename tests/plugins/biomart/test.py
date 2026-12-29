import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class Biomart(shared.LiteraturePlugin):
    names = ["browse_catalog", "query_annotations"]

    def test_batch_mapping_and_limits(self):
        inputs = {"filter": "hgnc_symbol", "values": "MB,HBB,MB", "attributes": "hgnc_symbol,ensembl_gene_id"}
        self.get.return_value = "MB\tENSG1\nHBB\tENSG2\n"
        data = self.call("query_annotations", limit=1, **inputs)
        self.assertEqual(data["records"], [{"hgnc_symbol": "MB", "ensembl_gene_id": "ENSG1"}])
        self.assertEqual(data["next_cursor"], "1")
        self.assertIn('value="MB,HBB"', self.get.call_args.kwargs["params"]["query"])
        for attr in ("bad<attribute>", "cdna"):
            self.call("query_annotations", error=True, **{**inputs, "attributes": attr})
        self.get.assert_called_once()

    def test_query_error_is_not_a_record(self):
        self.get.return_value = "Query ERROR: invalid field"
        self.call("browse_catalog", view="filters", error=True)


if __name__ == "__main__":
    unittest.main()
