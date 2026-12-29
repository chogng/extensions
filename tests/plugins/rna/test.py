import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class Rna(shared.LiteraturePlugin):
    names = ["search_families", "family_record", "family_archive", "search_sequence"]
    primary_client = "rfam"
    other_hosts = ["rnacentral.org"]
    structured_search = ["search_sequence"]

    def test_model_projects_header_only(self):
        self.get.return_value = "NAME     family\nACC      RF00001\nCOM     internal\n"
        data = self.call("family_archive", accession="RF00001", view="model")
        self.assertEqual(data["records"], [{"NAME": "family", "ACC": "RF00001"}])
        self.assertEqual(data["file"], "https://rfam.org/family/RF00001/cm")

    def test_exact_match_requires_original_string_and_sends_only_checksum(self):
        reply = {"results": [{"sequence": "NNNNNNNNNN", "rnacentral_id": "URS0000000001"}]}
        with patch.object(self.module.central, "get", return_value=reply) as request:
            result = self.call("search_sequence", identifier="AAAAAAAAAA")
            self.assertFalse(result["indexed"])
            self.assertEqual(list(request.call_args.kwargs["params"]), ["md5"])
            self.assertNotIn("AAAAAAAAAA", str(request.call_args))
            request.assert_called_once()

    def test_archive_source_paging_and_validation(self):
        original = "# STOCKHOLM 1.0\n" + "# comment\n" * 380 + "//\n"
        self.get.return_value = original
        args = {"accession": "RF00360", "view": "seed", "output": "source"}
        result = self.call("family_archive", **args)
        first, = result["records"]
        last, = self.call("family_archive", cursor=result["next_cursor"], **args)["records"]
        self.assertEqual(result["format"], "Stockholm")
        self.assertEqual(last["character_offset"], 3000)
        self.assertEqual(first["text"] + last["text"], original)
        self.get.return_value = "(A:1,B:1);"
        tree, = self.call("family_archive", view="tree", accession="RF00360")["records"]
        self.assertEqual(tree["tree"], self.get.return_value)
        self.call("family_archive", view="regions", accession="RF00360", output="source", error=True)
        self.assertEqual(self.get.call_count, 3)


if __name__ == "__main__":
    unittest.main()
