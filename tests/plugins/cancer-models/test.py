import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class CancerModels(shared.LiteraturePlugin):
    names = ["list_studies", "get_study", "gene_alterations"]
    primary_client = "portal"

    def test_frequency_counts_distinct_samples_without_disclosing_ids(self):
        events = [{"sampleId": v, "patientId": "private", "studyId": "test", "entrezGeneId": 1}
                  for v in ("sample-1", "sample-2", "sample-1")]
        self.get.side_effect = [events, {"studyId": "test", "sampleCount": 8}]
        with patch.object(self.module, "profile_and_cohort", return_value=("profile", "cohort")):
            result = self.call("gene_alterations", study_id="test", gene="1", view="frequency")
        self.assertEqual(result["records"][0]["fraction"], 0.25)
        self.assertNotIn("private", str(result))
        self.assertNotIn("sample-1", str(result))

    def test_blocks_non_public_study(self):
        self.get.return_value = {"studyId": "a", "publicStudy": False}
        self.call("get_study", study_id="a", error=True)


if __name__ == "__main__":
    unittest.main()
