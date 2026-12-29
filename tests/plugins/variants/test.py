import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class Variants(shared.LiteraturePlugin):
    names = ["search_variants", "get_variant", "variants_in_locus", "gene_constraint", "liftover_variant", "search_ncbi_variants", "get_ncbi_variants"]
    primary_client = "gnomad"
    other_hosts = ["eutils.ncbi.nlm.nih.gov"]
    structured_search = ["search_ncbi_variants"]

    def test_rsids_use_exact_links(self):
        links = {"linksets": [{"linksetdbs": [{"linkname": "snp_clinvar", "links": ["1", "2"]}]}]}
        with patch.object(self.module.ncbi, "get", side_effect=[links, {"result": {"1": {"uid": "1"}}}]) as get:
            result = self.call("search_ncbi_variants", database="clinvar", query="rs334", limit=1)
        self.assertTrue(get.call_args_list[0].args[0].endswith("elink.fcgi"))
        self.assertEqual(get.call_args_list[0].kwargs["params"]["id"], "334")
        self.assertEqual(result["next_cursor"], "1")

    def test_locus_exclusivity_and_size(self):
        for params in ({"gene": "X", "region": "1:1-2"}, {"region": "1:1-100001"}, {"region": "X:2-1"}):
            self.call("variants_in_locus", kind="small", error=True, **params)
        self.get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
