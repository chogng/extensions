import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class ProteinAnnotation(shared.LiteraturePlugin):
    names = ["search_families", "get_family", "family_membership", "search_atlas", "atlas_gene", "protein_network"]
    primary_client = "ebi"
    other_hosts = ["www.proteinatlas.org", "version-12-0.string-db.org"]

    def test_provider_url_cannot_redirect_requests(self):
        self.get.return_value = {"count": 3, "next": "https://other.example/other?cursor=YQ%3D%3D",
                                 "results": [{"metadata": {"accession": "PF00123"}}]}
        result = self.call("search_families", database="pfam", query="test")
        self.assertEqual(result["next_cursor"], "YQ==")
        self.call("search_families", database="pfam", query="test", cursor=result["next_cursor"])
        self.assertEqual(self.get.call_args.args[0], "/interpro/api/entry/pfam/")
        self.assertEqual(self.get.call_args.kwargs["params"]["cursor"], "YQ==")

    def test_atlas_local_pagination(self):
        data = [{"Gene": str(v)} for v in range(105)]
        with patch.object(self.module.atlas, "get", return_value=data):
            rows = self.call("search_atlas", query="gene", cursor="99", limit=2)["records"]
        self.assertEqual([row["Gene"] for row in rows], ["99", "100"])


if __name__ == "__main__":
    unittest.main()
