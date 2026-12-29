import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class DrugRegulatory(shared.LiteraturePlugin):
    names = ["search_applications", "get_application", "application_counts", "search_labels"]

    @unittest.skipIf(shared.ROOT.name == "0.1.0", "Added in 0.1.1")
    def test_each_tool_identifies_the_openfda_source(self):
        descriptions = {t["name"]: t["description"] for t in self.module.TOOLS}
        for name in self.names:
            with self.subTest(name=name):
                self.assertIn("openFDA", descriptions[name])

    def test_uses_reported_total(self):
        self.get.return_value = {"meta": {"results": {"total": 123}}, "results": [{"ignored": 1}]}
        data = self.call("application_counts", group="total")
        self.assertEqual(data["records"], [{"applications": 123}])

    def test_label_not_found_is_empty(self):
        self.get.side_effect = self.protocol.NotFound("empty")
        result = self.call("search_labels", query="empty")
        self.assertEqual(result["records"], [])
        self.assertEqual(result["total"], 0)


if __name__ == "__main__":
    unittest.main()
