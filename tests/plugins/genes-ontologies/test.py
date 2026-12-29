import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class GenesOntologies(shared.LiteraturePlugin):
    names = ["search_genes", "ontology_terms", "protein_links"]
    primary_client = "mygene"
    other_hosts = ["www.ebi.ac.uk", "reactome.org"]

    def test_alias_and_gene_pagination(self):
        self.get.return_value = {"total": 9, "hits": [{"_id": "123", "symbol": "MB", "alias": "ONE"}]}
        result = self.call("search_genes", query="MB", limit=1, cursor="2")
        self.assertEqual(result["records"][0]["aliases"], ["ONE"])
        self.assertEqual(result["next_cursor"], "3")
        self.assertEqual(self.get.call_args.kwargs["params"]["from"], 2)

    def test_ontology_catalog_projects_fields(self):
        obj = {"ontologyId": "go", "config": {"title": "Gene Ontology", "secret": "private"}}
        reply = {"_embedded": {"ontologies": [obj]}, "page": {"totalElements": 1}}
        with patch.object(self.module.ebi, "get", return_value=reply):
            row = self.call("ontology_terms", view="catalog")["records"][0]
        self.assertEqual(row, {"ontologyId": "go", "title": "Gene Ontology"})


if __name__ == "__main__":
    unittest.main()
