import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class Uniprot(shared.LiteraturePlugin):
    names = ["search_proteins", "get_protein"]
    protein = {"primaryAccession": "P02144", "uniProtkbId": "MYG_HUMAN",
               "entryType": "UniProtKB reviewed (Swiss-Prot)", "genes": [{"geneName": {"value": "MB"}}],
               "proteinDescription": {"recommendedName": {"fullName": {"value": "Myoglobin"}}},
               "uniProtKBCrossReferences": [{"database": "PDB", "id": "3RGK"}, {"database": "other", "id": "other"}],
               "sequence": {"length": 154, "value": "filtered"}}

    def test_query_and_next_link_only_provides_cursor(self):
        headers = {"x-total-results": "20", "link": '<https://test.invalid/path?cursor=a%2Bb&size=200>; rel="next"'}
        self.get.return_value = ({"results": [self.protein]}, headers)
        args = {"query": "gene:MB", "reviewed": True, "limit": 1}
        first = self.call("search_proteins", **args)
        self.assertEqual(first["total"], 20)
        self.assertEqual(self.params()["query"], ["(gene:MB) AND reviewed:true"])
        self.call("search_proteins", cursor=first["next_cursor"], **args)
        self.assertTrue(self.get.call_args.args[0].startswith("/uniprotkb/search?"))
        self.assertEqual(self.params()["size"], ["1"])
        self.assertEqual(self.params()["cursor"], ["a+b"])
        self.assertNotIn("sequence", self.params()["fields"][0])

    def test_lookup_and_structure_links(self):
        self.get.return_value = self.protein
        row, = self.call("get_protein", accession="p02144")["records"]
        self.assertEqual(row["genes"], ["MB"])
        self.assertEqual(row["title"], "Myoglobin")
        self.assertTrue(row["reviewed"])
        self.assertEqual(row["pdb_ids"], ["3RGK"])
        self.assertNotIn("filtered", str(row))
        self.call("get_protein", accession="A0A024RBG1", error=True)

    def test_invalid_inputs(self):
        self.call("get_protein", accession="P02144/../", error=True)
        self.call("search_proteins", query="test", reviewed=1, error=True)
        self.get.assert_not_called()

    @unittest.skipUnless(shared.ROOT.name == "0.2.0", "Added in 0.2.0")
    def test_batch_preserves_input_order_and_reports_missing_ids(self):
        self.get.return_value = {"results": [self.protein, {**self.protein, "primaryAccession": "P69905"}]}
        data = self.call("get_protein", accession="P69905,P02144,P68871")
        self.assertEqual(self.get.call_args.kwargs["params"]["accessions"], "P69905,P02144,P68871")
        self.assertEqual([row["accession"] for row in data["records"]], ["P69905", "P02144"])
        self.assertEqual(data["missing_ids"], ["P68871"])
        self.call("get_protein", accession="P02144,P68871", error=True)


if __name__ == "__main__":
    unittest.main()
