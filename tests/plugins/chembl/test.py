import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class Chembl(shared.LiteraturePlugin):
    names = ["search_compounds", "get_compound"]
    if shared.ROOT.name == "0.2.0":
        names = names + ["search_drugs", "search_targets", "get_compound_evidence"]
    compound = {"molecule_chembl_id": "CHEMBL25", "pref_name": "ASPIRIN", "first_approval": 1950,
                "molecule_synonyms": [{"molecule_synonym": "Aspirin"}, {"synonyms": "ASA"}, {"synonyms": "asa"}]}

    def test_search_and_pagination(self):
        self.get.return_value = {"molecules": [self.compound], "page_meta": {"total_count": 3}}
        result = self.call("search_compounds", query="one & two", limit=1, cursor="1")
        self.assertEqual(result["next_cursor"], "2")
        self.assertEqual(self.params()["offset"], ["1"])
        self.assertEqual(self.params()["q"], ["one & two"])
        self.assertNotIn("synonyms", result["records"][0])
        self.assertNotIn("molecule_structures", self.params()["only"][0])

    def test_identity_and_synonyms(self):
        self.get.return_value = self.compound
        row, = self.call("get_compound", chembl_id="chembl25")["records"]
        self.assertEqual(row["synonyms"], ["ASA"])
        self.assertEqual(row["url"], "https://www.ebi.ac.uk/chembl/explore/compound/CHEMBL25")
        self.call("get_compound", chembl_id="CHEMBL42", error=True)

    def test_bad_parameters(self):
        self.call("get_compound", chembl_id="CHEMBL25/../", error=True)
        self.call("search_compounds", query="a", cursor="-1", error=True)
        self.get.assert_not_called()

    @unittest.skipUnless(shared.ROOT.name == "0.2.0", "Added in 0.2.0")
    def test_admet_filters_assay_type_and_checks_compound(self):
        self.get.return_value = {"activities": [{"activity_id": 25, "molecule_chembl_id": "CHEMBL25"}],
                                 "page_meta": {"total_count": 1}}
        self.call("get_compound_evidence", chembl_id="CHEMBL25", view="admet")
        params = self.get.call_args.kwargs["params"]
        self.assertEqual((params["assay_type"], params["molecule_chembl_id"]), ("A", "CHEMBL25"))
        self.call("get_compound_evidence", chembl_id="CHEMBL26", view="activities", error=True)
        self.assertNotIn("assay_type", self.get.call_args.kwargs["params"])


if __name__ == "__main__":
    unittest.main()
