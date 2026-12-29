import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class Expression(shared.LiteraturePlugin):
    names = ["browse_catalog", "resolve_genes", "tissue_expression", "expression_associations"]

    def test_samples_project_public_fields_and_verify_page(self):
        self.get.return_value = {"paging_info": {"page": 0, "totalNumberOfItems": 2},
                                 "data": [{"sampleId": "sample", "subjectId": "private", "pathologyNotes": "hidden"}]}
        result = self.call("browse_catalog", view="samples", limit=1)
        self.assertEqual(result["records"], [{"sampleId": "sample"}])
        self.assertEqual(self.get.call_args.kwargs["params"]["datasetId"], "gtex_v10")
        self.call("browse_catalog", view="samples", limit=1, cursor=result["next_cursor"], error=True)


if __name__ == "__main__":
    unittest.main()
