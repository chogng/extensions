import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class Chemistry(shared.LiteraturePlugin):
    names = ["search_compounds", "get_compounds", "compound_evidence", "search_chebi", "chebi_record", "reactions", "binding_records"]
    primary_client = "pub"
    other_hosts = ["www.ebi.ac.uk", "sparql.rhea-db.org", "bindingdb.org"]
    structured_search = ["search_compounds"]

    def test_similarity_uses_cid_and_properties(self):
        self.get.side_effect = [{"IdentifierList": {"CID": [11, 22]}},
                                {"PropertyTable": {"Properties": [{"CID": 11}]}}]
        data = self.call("search_compounds", mode="similarity", query="11", limit=1)
        self.assertEqual(data["next_cursor"], "1")
        self.assertIn("/cid/11/property/", self.get.call_args.args[0])
        self.assertEqual(self.get.call_args_list[0].kwargs["params"]["Threshold"], 95)

    def test_free_form_sparql_is_never_accepted(self):
        with patch.object(self.module.rhea, "get") as request:
            self.call("reactions", query='term") } #', error=True)
            request.assert_not_called()
            request.return_value = {"results": {"bindings": [{"accession": {"value": "RHEA:10000"}}]}}
            self.assertEqual(self.call("reactions", query="glucose")["records"][0]["accession"], "RHEA:10000")
            self.assertTrue(request.call_args.kwargs["params"]["query"].startswith("PREFIX rh:"))


if __name__ == "__main__":
    unittest.main()
