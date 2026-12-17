import json
import sys
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class OpenAlex(shared.LiteraturePlugin):
    names = ["search_public_works", "get_public_work", "find_citing_works"]
    remotes = {"openalex": "mcp.openalex.org"}
    item = {"id": "https://openalex.org/W123", "doi": "https://doi.org/10.1234/A",
            "title": "Paper", "cited_by_count": 11, "is_retracted": False,
            "authorships": [{"author": {"display_name": "Li"}}], "referenced_works": ["https://openalex.org/W234"]}

    def test_official_connector_is_independent_of_public_tools(self):
        self.assertEqual(shared.SERVER_NAME, "openalex-public")
        self.assertEqual(shared.SERVERS["openalex"], {"type": "streamable-http", "url": "https://mcp.openalex.org/mcp"})
        if "servers" in shared.MANIFEST:
            self.assertEqual(shared.MANIFEST["servers"]["openalex"]["auth"], "oauth")
            self.assertIsNone(shared.MANIFEST["servers"]["openalex-public"]["auth"])
            return
        extension = shared.MANIFEST["extensions"]
        connector, = extension["io.github.chogng.extensions"]["capabilities"]
        declaration = json.loads((shared.ROOT / connector["path"]).read_bytes())
        self.assertEqual((connector["kind"], declaration["authentication"], declaration["mcpServer"]),
                         ("connector", "oauth", "openalex"))
        ash = extension["io.github.chogng.ash"]
        self.assertEqual(ash["contributions"]["connectors"][0]["mcpServer"], "openalex")
        self.assertEqual(ash["credentialSlots"][0]["requiredFor"], ["connector:openalex", "mcp:openalex"])

    def test_search_and_citations(self):
        self.get.return_value = {"results": [self.item, self.item]}
        paper, = self.call("search_public_works", query="solar & energy", limit=1)["records"]
        params = parse_qs(urlsplit(self.get.call_args.args[0]).query)
        self.assertEqual(params["search"], ["solar & energy"])
        self.assertNotIn("api_key", params)
        self.assertEqual(paper["authors"], ["Li"])
        self.assertEqual(paper["cited_by_count"], 11)
        self.call("find_citing_works", work_id="W234")
        self.assertEqual(parse_qs(urlsplit(self.get.call_args.args[0]).query)["filter"], ["referenced_works:W234"])

    def test_resolve_work_and_verify_record(self):
        self.get.return_value = self.item
        paper, = self.call("get_public_work", identifier="10.1234/a")["records"]
        self.assertEqual(paper["references"], ["W234"])
        self.assertEqual(paper["work_id"], "W123")
        self.call("get_public_work", identifier="https://openalex.org/W123")
        self.call("get_public_work", identifier="W234", error=True)
        self.call("get_public_work", identifier="10.1234/b", error=True)

    def test_no_request_for_invalid_work(self):
        self.call("find_citing_works", work_id="W123&filter=other", error=True)
        self.call("get_public_work", identifier="https://example.org", error=True)
        self.get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
