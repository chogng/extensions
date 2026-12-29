import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class ResearchResources(shared.LiteraturePlugin):
    names = ["search_grants", "search_antibodies", "get_antibody", "registry_statistics"]
    primary_client = "grants"
    other_hosts = ["www.antibodyregistry.org"]

    def test_grant_pagination_and_projection(self):
        self.get.return_value = {"errorcode": 0, "token": "secret",
                                 "data": {"startRecord": 1, "hitCount": 4, "oppHits": [{"id": "123", "title": "Test"}]}}
        result = self.call("search_grants", query="education", cursor="1", limit=1)
        self.assertEqual(result["next_cursor"], "2")
        self.assertEqual(self.get.call_args.kwargs["body"]["startRecordNum"], 1)
        self.assertNotIn("secret", str(result))
        self.call("search_grants", query="education", cursor="2", limit=1, error=True)

    def test_normalize_antibody_identifier(self):
        item = self.module.antibody({"accession": 123, "extra": "ignore"})
        self.assertEqual(item["rrid"], "RRID:AB_123")
        self.assertNotIn("extra", item)


if __name__ == "__main__":
    unittest.main()
