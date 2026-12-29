import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class Pdb(shared.LiteraturePlugin):
    names = ["search_structures", "get_structure"]
    other_hosts = ["data.rcsb.org"]
    entry = {"rcsb_id": "4HHB", "struct": {"title": "Structure"},
             "rcsb_entry_info": {"resolution_combined": [1.74]},
             "rcsb_primary_citation": {"pdbx_database_id_DOI": "10.1234/paper", "pdbx_database_id_PubMed": 6726807}}

    def setUp(self):
        super().setUp()
        self.details = self.enter_mock(patch.object(self.module.catalog, "get"))
        self.assertEqual(self.module.catalog.host, self.other_hosts[0])

    def test_search_batches_metadata_in_rank_order(self):
        self.get.return_value = {"result_set": [{"identifier": "4HHB"}, {"identifier": "1MBN"}], "total_count": 5}
        self.details.return_value = {"data": {"entries": [{"rcsb_id": "1MBN"}, self.entry]}}
        result = self.call("search_structures", query="a & b", cursor="2", limit=2)
        request = json.loads(self.params()["json"][0])
        self.assertEqual(request["request_options"]["paginate"], {"start": 2, "rows": 2})
        self.assertEqual(request["query"]["parameters"]["value"], "a & b")
        self.assertEqual(result["next_cursor"], "4")
        self.assertEqual([row["pdb_id"] for row in result["records"]], ["4HHB", "1MBN"])
        self.details.assert_called_once()
        self.assertNotIn("a & b", self.params(self.details.call_args)["query"][0])

    def test_extended_id_and_errors(self):
        self.details.return_value = {"data": {"entries": [self.entry]}}
        row, = self.call("get_structure", pdb_id="pdb_00004hhb")["records"]
        self.assertEqual(row["publication"]["pmid"], "6726807")
        self.assertEqual(row["resolution_angstrom"], [1.74])
        self.call("get_structure", pdb_id="1MBN", error=True)
        self.details.return_value = {"errors": [{"message": "bad query"}]}
        self.call("get_structure", pdb_id="1MBN", error=True)
        self.details.return_value = {"data": {"entries": [None]}}
        self.call("get_structure", pdb_id="1MBN", error=True)

    def test_empty_and_untrusted_ids_do_not_trigger_detail_requests(self):
        self.get.return_value = None
        self.assertEqual(self.call("search_structures", query="none")["records"], [])
        self.call("get_structure", pdb_id='4"]){bad}', error=True)
        self.get.return_value = {"result_set": [{"identifier": "bad()"}], "total_count": 1}
        self.call("search_structures", query="test", error=True)
        self.details.assert_not_called()


if __name__ == "__main__":
    unittest.main()
