"""Offline checks for the independently packaged literature tools."""

import gzip
import importlib
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from release import mcp_servers

sys.dont_write_bytecode = True
NAME = Path(sys.argv[0]).resolve().parent.name
ROOT = Path(__file__).resolve().parents[1] / "src/plugins" / NAME / sys.argv.pop(1)
MANIFEST = json.loads((ROOT / "plugin.json").read_bytes())
SERVERS = mcp_servers(ROOT, MANIFEST)
SERVER_NAME, = [name for name, entry in SERVERS.items() if entry["type"] == "stdio"]
SERVER = SERVERS[SERVER_NAME]
sys.path.insert(0, str(ROOT / "server"))


def request(method, **params):
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}


class LiteraturePlugin(unittest.TestCase):
    primary_client = "client"
    structured_search = ()

    def setUp(self):
        self.module = importlib.import_module(Path(SERVER["command"]).stem)
        client = getattr(self.module, self.primary_client)
        self.host = client.host
        self.protocol = importlib.import_module("literature_mcp")
        self.get = self.enter_mock(patch.object(client, "get"))

    def params(self, call=None):
        return parse_qs(urlsplit((call or self.get.call_args).args[0]).query)

    def enter_mock(self, target):
        self.addCleanup(target.stop)
        return target.start()

    def call(self, name, error=False, **args):
        reply = self.protocol.handle(request("tools/call", name=name, arguments=args),
                                     NAME, self.module.TOOLS, self.module.invoke)["result"]
        text = reply["content"][0]["text"]
        self.assertEqual(reply["isError"], error, text)
        if error:
            return text
        self.assertEqual(reply["structuredContent"], json.loads(text))
        return reply["structuredContent"]

    def test_packaged_process(self):
        remotes = getattr(self, "remotes", {})
        self.assertEqual(set(SERVERS), {SERVER_NAME, *remotes})
        ash = MANIFEST if "id" in MANIFEST else MANIFEST["extensions"]["io.github.chogng.ash"]
        self.assertTrue(SERVER["command"].startswith("./server/"))
        if MANIFEST.get("$schema") == "https://agent-plugins.org/schemas/1.1.0/plugin.schema.json":
            hosts = [self.host, *getattr(self, "other_hosts", [])]
            self.assertEqual(ash["permissions"], [{"type": "network", "hosts": hosts}])
            settings = ash["servers"][SERVER_NAME]
            self.assertEqual(settings["tools"], self.names)
            self.assertEqual(settings["runtime"]["type"], "python")
            self.assertEqual(settings["urlType"], "api")
            self.assertEqual(urlsplit(settings["url"]).hostname, self.host)
            self.assertEqual(SERVER["args"], [])
        else:
            self.assertCountEqual(ash["permissions"], [
                {"type": "process", "executable": SERVER["command"][2:]},
                {"type": "network", "hosts": [self.host, *remotes.values()]},
            ])
        invalid = {} if self.module.TOOLS[0]["inputSchema"]["required"] else {"unexpected": True}
        messages = [request("initialize", protocolVersion="2025-06-18"),
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    request("tools/list"), request("tools/call", name=self.names[0], arguments=invalid),
                    request("tools/call", name="unknown"), request("ping")]
        payload = '{"\n' + 'x' * 40000 + '\n' + ''.join(json.dumps(m) + '\n' for m in messages)
        proc = subprocess.run([sys.executable, "-I", "-B", SERVER["command"], *SERVER["args"]],
                              cwd=ROOT, input=payload, text=True, capture_output=True, check=True, timeout=10)
        bad, large, init, listed, missing, unknown, pong = map(json.loads, proc.stdout.splitlines())
        self.assertEqual([bad["error"]["code"], large["error"]["code"]], [-32700, -32700])
        self.assertEqual(init["result"]["serverInfo"], {"name": SERVER_NAME, "version": ROOT.name})
        tools = listed["result"]["tools"]
        self.assertEqual([t["name"] for t in tools], self.names)
        if hasattr(self.protocol, "SEARCH"):
            for spec in tools:
                if spec["name"].startswith("search_"):
                    properties = spec["inputSchema"]["properties"]
                    if spec["name"] in self.structured_search:
                        if "cursor" in properties:
                            self.assertEqual(properties["cursor"], self.protocol.CURSOR)
                        continue
                    for key, schema in self.protocol.SEARCH.items():
                        self.assertEqual(properties[key], schema)
        if "id" in MANIFEST:
            self.assertEqual(MANIFEST.get("servers", {}).get(SERVER_NAME, MANIFEST)["tools"], self.names)
        self.assertTrue(all(t["annotations"]["readOnlyHint"] and t["annotations"]["openWorldHint"] for t in tools))
        self.assertTrue(missing["result"]["isError"])
        self.assertEqual(unknown["error"]["code"], -32602)
        self.assertEqual(pong["result"], {})

    @patch.dict("os.environ", HTTPS_PROXY="")
    def test_transport(self):
        with patch.object(self.protocol.http.client, "HTTPSConnection") as connect:
            response = connect.return_value.getresponse.return_value
            client = self.protocol.Client(self.host)
            for status, expected in [(404, "No record"), (429, "rate limit"), (302, "HTTP 302")]:
                response.status = status
                with self.assertRaisesRegex(ValueError, expected):
                    client.get("/query")
            response.status = 200
            for data, xml in [(b"a" * (self.protocol.MAX_RESPONSE + 1), False),
                              (b"not JSON", False), (b"<entry>", True),
                              (b'<!DOCTYPE a [<!ENTITY x "123">]><a>&x;</a>', True)]:
                response.read.return_value = data
                with self.assertRaises(ValueError):
                    client.get("/query", xml=xml)
            connect.assert_called_with(self.host, timeout=15)
            self.assertEqual(connect.call_count, connect.return_value.close.call_count)

    @patch.dict("os.environ", HTTPS_PROXY="")
    def test_dropped_connections_never_replay_posts(self):
        if not hasattr(self.protocol, "TransportError"):
            self.skipTest("Archived transport has no retry policy")
        with patch.object(self.protocol.http.client, "HTTPSConnection") as connect, \
                patch.object(self.protocol.time, "sleep"):
            api = self.protocol.Client(self.host)
            conn = connect.return_value
            response = conn.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"ok": true}'
            conn.request.side_effect = [ConnectionResetError(), None]
            self.assertTrue(api.get("/read")["ok"])
            self.assertEqual([call.args[0] for call in conn.request.call_args_list], ["GET", "GET"])
            conn.request.side_effect = ConnectionResetError()
            with self.assertRaises(self.protocol.TransportError):
                api.get("/read")
            self.assertEqual(conn.request.call_count, 4)
            for arg in ("body", "form"):
                conn.request.reset_mock()
                with self.assertRaises(self.protocol.TransportError):
                    api.get("/query", **{arg: {"value": "a b"}})
                self.assertEqual(conn.request.call_count, 1)
                self.assertEqual(conn.request.call_args.args[0], "POST")

    @patch.dict("os.environ", HTTPS_PROXY="")
    def test_bounded_compression_and_fixed_read_requests(self):
        if not hasattr(self.protocol.Client, "graphql"):
            self.skipTest("Archived transport has no GraphQL reader")
        with patch.object(self.protocol.http.client, "HTTPSConnection") as connect:
            api = self.protocol.Client(self.host, max_bytes=512)
            api_name = 'query Record($id:String!) { record(id:$id) { title } }'
            response = connect.return_value.getresponse.return_value
            response.status = 200
            data = b'{"data":{"record":{"title":"Sample"}}}'
            response.read.return_value = gzip.compress(gzip.compress(data))
            self.assertEqual(api.graphql("/records", api_name, id="a&b")["record"]["title"], "Sample")
            payload = json.loads(connect.return_value.request.call_args.kwargs["body"])
            self.assertEqual(payload, {"query": api_name, "variables": {"id": "a&b"}})
            with self.assertRaisesRegex(ValueError, "read query"):
                api.graphql("/records", "mutation Test { missing }")
            with self.assertRaisesRegex(ValueError, "path"):
                api.get("//other.example/")
            self.assertEqual(connect.call_count, 1)
            response.read.return_value = gzip.compress(gzip.compress(b" " * 513))
            with self.assertRaisesRegex(ValueError, "too large"):
                api.get("/records")
            response.read.return_value = b'{"data":{"record":null},"errors":[{"message":"Sample"}]}'
            with self.assertRaisesRegex(ValueError, "could not complete"):
                api.graphql("/records", api_name, id="missing")
            response.read.return_value = b"<!DOCTYPE html><html>Service error</html>"
            with self.assertRaisesRegex(ValueError, "web page"):
                api.get("/records", text=True)

    def test_schema_rejects_unknown_arguments_for_every_tool(self):
        for spec in self.module.TOOLS:
            with self.subTest(name=spec["name"]):
                schema = spec["inputSchema"]
                self.assertFalse(schema["additionalProperties"])
                self.assertTrue(set(schema["required"]).issubset(schema["properties"]))
                self.assertTrue(spec["description"])
                self.call(spec["name"], error=True, url="https://example.org")
        self.get.assert_not_called()

    def test_invalid_fields_never_leave_process(self):
        for args in [{"query": "secret", "limit": True}, {"query": " "},
                     {"query": "test", "url": "https://example.org"}, {"query": "test", "limit": 11}]:
            self.call(self.names[0], error=True, **args)
        self.get.assert_not_called()

    def test_managed_transport(self):
        if not hasattr(self.protocol, "SEARCH"):
            return  # Archived transports predate the common pagination contract.
        with patch.dict("os.environ", HTTPS_PROXY="http://127.0.0.1:45678"), \
                patch.object(self.protocol.http.client, "HTTPSConnection") as connect:
            client = self.protocol.Client(self.host)
            conn = connect.return_value
            conn.request.side_effect = OSError("proxy failed")
            with self.assertRaisesRegex(ValueError, "Cannot reach"):
                client.get("/query")
            connect.assert_called_once_with("127.0.0.1", 45678, timeout=15)
            conn.set_tunnel.assert_called_once_with(self.host, 443)
            conn.close.assert_called_once()
            with patch.dict("os.environ", HTTPS_PROXY="http://example.org:8080"), \
                    self.assertRaisesRegex(ValueError, "Invalid managed"):
                client.get("/query")
            self.assertEqual(connect.call_count, 1)
            conn.request.side_effect = OSError("Tunnel connection failed: 403 Forbidden")
            with self.assertRaisesRegex(ValueError, "Ash blocked") as blocked:
                client.get("/query?private=value")
            self.assertNotIn("private", str(blocked.exception))
            self.assertEqual(connect.call_count, 2)
            self.assertEqual(conn.set_tunnel.call_count, 2)
            conn.request.side_effect = TimeoutError("details")
            with self.assertRaisesRegex(ValueError, "timed out"):
                self.protocol.Client(self.host, timeout=24).get("/query")
            connect.assert_called_with("127.0.0.1", 45678, timeout=24)
