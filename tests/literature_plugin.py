"""Offline checks for the independently packaged literature tools."""

import importlib
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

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
    def setUp(self):
        self.module = importlib.import_module(NAME)
        self.host = self.module.client.host
        self.protocol = importlib.import_module("literature_mcp")
        self.get = self.enter_mock(patch.object(self.module.client, "get"))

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
            self.assertEqual(ash["permissions"], [{"type": "network", "hosts": [self.host]}])
        else:
            self.assertCountEqual(ash["permissions"], [
                {"type": "process", "executable": SERVER["command"][2:]},
                {"type": "network", "hosts": [self.host, *remotes.values()]},
            ])
        messages = [request("initialize", protocolVersion="2025-06-18"),
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    request("tools/list"), request("tools/call", name=self.names[0], arguments={}),
                    request("tools/call", name="unknown"), request("ping")]
        payload = '{"\n' + 'x' * 40000 + '\n' + ''.join(json.dumps(m) + '\n' for m in messages)
        proc = subprocess.run([sys.executable, "-I", "-B", SERVER["command"], *SERVER["args"]],
                              cwd=ROOT, input=payload, text=True, capture_output=True, check=True, timeout=10)
        bad, large, init, listed, missing, unknown, pong = map(json.loads, proc.stdout.splitlines())
        self.assertEqual([bad["error"]["code"], large["error"]["code"]], [-32700, -32700])
        self.assertEqual(init["result"]["serverInfo"], {"name": SERVER_NAME, "version": ROOT.name})
        tools = listed["result"]["tools"]
        self.assertEqual([t["name"] for t in tools], self.names)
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

    def test_invalid_fields_never_leave_process(self):
        for args in [{"query": "secret", "limit": True}, {"query": " "},
                     {"query": "test", "url": "https://example.org"}, {"query": "test", "limit": 11}]:
            self.call(self.names[0], error=True, **args)
        self.get.assert_not_called()
