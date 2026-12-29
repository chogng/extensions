import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class Zinc(shared.LiteraturePlugin):
    names = ["get_substances", "search_supplier", "check_search", "search_smiles"]
    primary_client = "cart"
    other_hosts = ["sw.docking.org"]
    structured_search = ["search_supplier", "search_smiles"]

    task = "00000000-0000-4000-8000-000000000001"

    def test_reusable_task_and_catalog_filter(self):
        item = {"zinc_id": "ZINCgs0000000OAi", "tranche": {"h_num": "H16", "p_num": "P220"},
                "catalogs": [{"supplier_code": "example"}, {"supplier_code": "other"}]}
        self.get.side_effect = [{"task": self.task}, {"status": "SUCCESS", "result": {"zinc22": [item], "logs": ["private"]}}]
        result = self.call("search_supplier", code="example", candidate_ids=item["zinc_id"])
        row = result["records"][0]
        self.assertEqual(row["catalogs"], [{"supplier_code": "example"}])
        self.assertEqual(row["archive"]["path_pattern"], "zinc-22*/H16/H16P220/")
        self.assertNotIn("private", str(result))
        self.assertEqual(self.get.call_args_list[0].kwargs["form"]["zinc_ids"], item["zinc_id"])

    def test_pending_and_input_validation(self):
        with patch.object(self.module.time, "sleep"):
            self.get.return_value = {"status": "PROGRESS", "result": []}
            result = self.call("check_search", task_id=self.task)
            self.assertEqual((result["status"], result["records"]), ("pending", []))
            self.assertEqual(result["task_id"], self.task)
        self.get.reset_mock()
        self.call("check_search", task_id="../bad", error=True)
        self.get.assert_not_called()

    def test_empty_cart_result_marks_separate_index(self):
        self.get.side_effect = [{"task": self.task}, {"status": "SUCCESS", "result": {"zinc22": []}}]
        data = "Smiles\tScore\tScore\tDist\tAnonDist\nC ZINC000000000001\t1\t1\t0\t0\n"
        with patch.object(self.module.world, "get", return_value=data):
            value = self.call("search_smiles", smiles="C")
        self.assertEqual(value["records"][0]["collection"], "SmallWorld all-ZINC")


if __name__ == "__main__":
    unittest.main()
