import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class OmicsArchives(shared.LiteraturePlugin):
    names = ["search_experiments", "get_experiment", "list_metabolights", "get_metabolights", "metabolights_files", "search_mgnify", "get_mgnify"]
    primary_client = "ebi"
    other_hosts = ["ftp.ebi.ac.uk"]

    def test_file_index_fallback_is_labeled(self):
        files = [[{"path": "a", "attributes": [{"name": "Samples", "value": "a, b, a"}]}]]
        self.get.side_effect = [self.protocol.NotFound("no table"), {"accno": "E-MTAB-1", "section": {"files": files}}]
        result = self.call("get_experiment", id="E-MTAB-1", view="samples")
        self.assertEqual(result["records"], [{"Sample Name": "a"}, {"Sample Name": "b"}])
        self.assertEqual(result["table"], "BioStudies file index")

    def test_sample_table_uses_fixed_host_and_public_fields(self):
        self.get.return_value = {"isPublic": True, "ftpLink": "ftp://example.org/biostudies/fire/E-MTAB-/001/E-MTAB-1"}
        with patch.object(self.module.files, "get", return_value="Sample Name\tNotes\nA\tprivate\n") as fetch:
            data = self.call("get_experiment", id="E-MTAB-1", view="samples")
            self.assertEqual(self.module.files.host, "ftp.ebi.ac.uk")
            self.assertEqual(fetch.call_args.args[0], "/biostudies/fire/E-MTAB-/001/E-MTAB-1/Files/E-MTAB-1.sdrf.txt")
        self.assertEqual(data["records"], [{"Sample Name": "A"}])

    def test_metabolights_omits_private_listing(self):
        self.get.return_value = {"study": [{"file": "a"}], "private": [{"file": "b"}], "obfuscationCode": "x"}
        self.assertEqual(self.call("metabolights_files", id="MTBLS1")["records"], [{"file": "a"}])


if __name__ == "__main__":
    unittest.main()
