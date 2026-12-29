import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class OpenAlex(shared.LiteraturePlugin):
    names = ["search_public_works", "get_public_work", "find_citing_works"]
    remotes = {"openalex": "mcp.openalex.org"}
    if shared.ROOT.name == "0.3.0":
        names = names + ["find_references", "find_profiles"]
    item = {"id": "https://openalex.org/W123", "doi": "https://doi.org/10.1234/A",
            "title": "Paper", "cited_by_count": 11, "is_retracted": False,
            "authorships": [{"author": {"display_name": "Li"}}], "referenced_works": ["https://openalex.org/W234"]}

    def test_official_connector_is_independent_of_public_tools(self):
        self.assertEqual(shared.SERVER_NAME, "openalex-public")
        self.assertEqual(shared.SERVERS["openalex"], {"type": "streamable-http", "url": "https://mcp.openalex.org/mcp"})
        ash = shared.MANIFEST.get("extensions", {}).get("io.github.chogng.ash", {})
        settings = ash.get("servers", shared.MANIFEST.get("servers"))
        if settings:
            self.assertEqual(settings["openalex"]["auth"], "oauth")
            public = settings["openalex-public"]
            self.assertIsNone(public.get("auth"))
            if "io.github.chogng.ash" in shared.MANIFEST.get("extensions", {}) and "servers" in ash:
                self.assertEqual((public["urlType"], public["url"]), ("api", "https://api.openalex.org"))
                self.assertEqual(public["runtime"], {"type": "python", "version": "~3.13.0", "dependencies": []})
                self.assertEqual(public["tools"], self.names)
                self.assertEqual(shared.SERVERS["openalex-public"]["args"], [])
            return
        extension = shared.MANIFEST["extensions"]
        connector, = extension["io.github.chogng.extensions"]["capabilities"]
        declaration = json.loads((shared.ROOT / connector["path"]).read_bytes())
        self.assertEqual((connector["kind"], declaration["authentication"], declaration["mcpServer"]),
                         ("connector", "oauth", "openalex"))
        ash = extension["io.github.chogng.ash"]
        self.assertEqual(ash["contributions"]["connectors"][0]["mcpServer"], "openalex")
        self.assertEqual(ash["credentialSlots"][0]["requiredFor"], ["connector:openalex", "mcp:openalex"])

    @unittest.skipUnless(shared.ROOT.name.startswith(("0.2.", "0.3.")), "Managed proxy support starts in 0.2.0")
    def test_managed_proxy_uses_connect_and_never_retries_directly(self):
        with patch.dict(os.environ, HTTPS_PROXY="http://127.0.0.1:45678"), \
                patch.object(self.protocol.http.client, "HTTPSConnection") as connect:
            client = self.protocol.Client(self.host)
            connect.return_value.request.side_effect = OSError("denied")
            with self.assertRaisesRegex(ValueError, "Cannot reach"):
                client.get("/works")
            connect.assert_called_once_with("127.0.0.1", 45678, timeout=15)
            connect.return_value.set_tunnel.assert_called_once_with("api.openalex.org", 443)
            for invalid in ["http://invalid:80", "http://127.0.0.1:65536", "http://127.0.0.1:80/path"]:
                os.environ["HTTPS_PROXY"] = invalid
                with self.assertRaisesRegex(ValueError, "Invalid managed"):
                    client.get("/works")
            self.assertEqual(connect.call_count, 1)
            os.environ["HTTPS_PROXY"] = "http://10.0.2.2:45678/"
            with patch.object(sys, "platform", "linux"), self.assertRaisesRegex(ValueError, "Cannot reach"):
                client.get("/works")
            connect.assert_called_with("10.0.2.2", 45678, timeout=15)
            with patch.object(sys, "platform", "darwin"), self.assertRaisesRegex(ValueError, "Invalid managed"):
                client.get("/works")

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

    @unittest.skipUnless(shared.ROOT.name in ("0.2.1", "0.3.0"), "Cursor support starts in 0.2.1")
    def test_public_search_and_citation_pages(self):
        self.get.return_value = {"results": [self.item], "meta": {"count": 3}}
        for tool, args in (("search_public_works", {"query": "solar"}),
                           ("find_citing_works", {"work_id": "W234"})):
            data = self.call(tool, limit=1, cursor="1", **args)
            self.assertEqual(self.params()["page"], ["2"])
            self.assertEqual(data["next_cursor"], "2")
            self.call(tool, limit=2, cursor="1", error=True, **args)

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

    @unittest.skipUnless(shared.ROOT.name == "0.3.0", "Added in 0.3.0")
    def test_reference_direction_and_profile_identity(self):
        self.get.return_value = {"results": [self.item], "meta": {"count": 4}}
        result = self.call("find_references", work_id="W234", limit=1)
        self.assertEqual(self.get.call_args.kwargs["params"]["filter"], "cited_by:W234")
        self.assertEqual(result["next_cursor"], "1")
        self.get.return_value = {"id": "https://openalex.org/A55", "display_name": "Example"}
        self.call("find_profiles", entity="author", query="A56", error=True)
        self.assertEqual(self.get.call_args.args[0], "/authors/A56")


if __name__ == "__main__":
    unittest.main()
