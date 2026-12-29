import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class HumanGenetics(shared.LiteraturePlugin):
    names = ["search_gwas", "get_gwas_record", "phenotype_catalog", "phenotype_associations"]
    primary_client = "ebi"
    other_hosts = ["r12.finngen.fi", "pheweb.jp"]
    structured_search = ["search_gwas"]

    def test_current_filter_names(self):
        self.get.return_value = {"page": {"number": 0, "totalElements": 0, "totalPages": 0}}
        for view, value, param in [("gene_associations", "FTO", "mapped_gene"), ("studies", "body height", "efo_trait"),
                                   ("trait_associations", "OBA_VT0001253", "efo_id"), ("variant_associations", "rs1", "rs_id")]:
            self.call("search_gwas", view=view, query=value)
            self.assertEqual(self.get.call_args.kwargs["params"][param], value)

    def test_panel_specific_cohort_fields(self):
        response = {"results": [{"phenocode": "A", "pval": 0.1}, {"phenocode": "B", "pval": 0.01, "path": "private"}]}
        with patch.object(self.module.CLIENTS["finngen"], "get", return_value=response):
            result = self.call("phenotype_associations", panel="finngen", variant="1:100:A:G", limit=1)
        self.assertEqual(result["records"], [{"phenocode": "B", "pval": 0.01}])
        self.assertEqual(result["build"], "GRCh38")
        self.call("phenotype_associations", panel="bbj", gene="HBB", error=True)


if __name__ == "__main__":
    unittest.main()
