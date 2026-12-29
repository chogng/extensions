import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class ClinicalTrials(shared.LiteraturePlugin):
    names = ["search_studies", "get_study"]
    study = {"protocolSection": {
        "identificationModule": {"nctId": "NCT01234567", "briefTitle": "Walking"},
        "statusModule": {"overallStatus": "COMPLETED", "completionDateStruct": {"date": "2024-11", "type": "ACTUAL"}},
        "designModule": {"enrollmentInfo": {"count": 58, "type": "ACTUAL"}},
        "referencesModule": {"references": [{"pmid": "222", "type": "BACKGROUND"}, {"type": "RESULT"}]},
        "contactsLocationsModule": {"email": "never@example.org"},
    }, "hasResults": False}

    def test_total_only_on_first_page(self):
        self.get.side_effect = [{"studies": [self.study], "totalCount": 2, "nextPageToken": "a+b/c="},
                                {"studies": [self.study]}]
        args = {"query": "walk & run", "limit": 1, "status": "COMPLETED"}
        first = self.call("search_studies", **args)
        self.assertEqual(self.params()["filter.overallStatus"], ["COMPLETED"])
        self.assertEqual(self.params()["query.term"], ["walk & run"])
        self.assertEqual(first["total"], 2)
        self.assertFalse(first["records"][0]["has_results"])
        last = self.call("search_studies", cursor=first["next_cursor"], **args)
        self.assertEqual(self.params()["pageToken"], ["a+b/c="])
        self.assertNotIn("total", last)
        self.assertNotIn("next_cursor", last)

    def test_detail_and_identity(self):
        self.get.return_value = self.study
        row, = self.call("get_study", nct_id="nct01234567")["records"]
        self.assertEqual(row["enrollment"], 58)
        self.assertEqual(row["completion_type"], "ACTUAL")
        self.assertEqual(row["publications"], [{"pmid": "222", "type": "BACKGROUND"}])
        self.assertNotIn("never@", str(row))
        self.call("get_study", nct_id="NCT99999999", error=True)

    def test_invalid_id_or_status(self):
        self.call("get_study", nct_id="NCT123", error=True)
        self.call("search_studies", query="walk", status="RECRUITING&x=1", error=True)
        self.get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
