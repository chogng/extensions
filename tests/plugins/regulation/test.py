import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class Regulation(shared.LiteraturePlugin):
    names = ["browse_jaspar", "matrix_record", "search_binding_datasets", "get_binding_dataset"]
    primary_client = "jaspar"
    other_hosts = ["unibind.uio.no"]
    structured_search = ["search_binding_datasets"]

    def test_jaspar_page_and_filter_validation(self):
        self.get.return_value = {"count": 3, "next": None, "results": [{"matrix_id": "M2"}]}
        result = self.call("browse_jaspar", view="matrices", query="test", cursor="1", limit=1)
        self.assertEqual(self.get.call_args.kwargs["params"]["page"], 2)
        self.assertEqual(result["next_cursor"], "2")
        self.call("browse_jaspar", view="releases", query="unused", error=True)
        self.get.assert_called_once()


if __name__ == "__main__":
    unittest.main()
