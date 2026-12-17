import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import bundle_mcp_dependencies as bundler


class OfflineDependenciesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.selector = "plugins/test/1.0.0"
        self.output = self.root / "output"
        self.archives = self.root / "archives"
        self.archives.mkdir()
        self.source = self.root / "src" / self.selector
        (self.source / "mcp").mkdir(parents=True)
        self.path = self.source / "mcp/server.json"
        manifest = self.root / "catalog" / f"{self.selector}.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(
            json.dumps(
                {
                    "capabilities": [
                        {"kind": "mcp", "path": "mcp/server.json"},
                        {"kind": "mcp", "path": "mcp/other.json"},
                    ]
                }
            )
        )
        data = b"pinned archive"
        digest = hashlib.sha256(data).hexdigest()
        self.archive = self.archives / f"{digest}.tgz"
        self.archive.write_bytes(data)
        self.lock = {
            "type": "node",
            "version": ">=20",
            "dependencies": [
                {
                    "name": "@demo/example",
                    "version": "1.2.3",
                    "artifacts": [{"target": "any", "sha256": digest}],
                }
            ],
        }
        self.definition = {"transport": "stdio", "runtime": self.lock}
        self.path.write_text(json.dumps(self.definition))
        (self.source / "mcp/other.json").write_text(json.dumps(self.definition))

    def test_portable_manifest_without_extensions_has_no_runtime_lock(self):
        (self.source / "plugin.json").write_text(json.dumps({
            "$schema": "https://agent-plugins.org/schemas/1.1.0/plugin.schema.json", "name": "sample",
        }))
        self.assertEqual(list(bundler.runtime_locks(self.root, self.selector, self.source)), [])

    def test_local_archives_are_deduplicated_without_network_or_input_changes(self):
        with patch.object(
            bundler.urllib.request, "build_opener", side_effect=AssertionError
        ):
            count = bundler.stage(self.root, self.selector, self.output, self.archives)
        self.assertEqual(count, 1)
        for name in ["server", "other"]:
            staged = json.loads((self.output / f"mcp/{name}.json").read_bytes())
            self.assertEqual(staged["runtime"]["dependencySource"], "bundled")
        self.assertEqual(json.loads(self.path.read_bytes()), self.definition)
        self.assertEqual(
            (self.output / bundler.DIRECTORY / self.archive.name).read_bytes(),
            self.archive.read_bytes(),
        )
        with self.assertRaises(ValueError):
            bundler.stage(self.root, self.selector, self.output, self.archives)

    def test_agent_plugin_bundles_named_runtime_locks_in_one_manifest(self):
        key = "io.github.chogng.extensions"
        plugin = {"extensions": {key: {"mcpRuntimes": {"one": self.lock, "two": self.lock}}}}
        (self.source / "plugin.json").write_text(json.dumps(plugin))
        count = bundler.stage(self.root, self.selector, self.output, self.archives)
        self.assertEqual(count, 1)
        staged = json.loads((self.output / "plugin.json").read_bytes())
        for lock in staged["extensions"][key]["mcpRuntimes"].values():
            self.assertEqual(lock["dependencySource"], "bundled")
        self.assertEqual(json.loads((self.source / "plugin.json").read_bytes()), plugin)

    def test_single_server_runtime_lock(self):
        key = "io.github.chogng.extensions"
        plugin = {"extensions": {key: {"mcp_runtimes": self.lock}}}
        (self.source / "plugin.json").write_text(json.dumps(plugin))
        self.assertEqual(bundler.stage(self.root, self.selector, self.output, self.archives), 1)
        staged = json.loads((self.output / "plugin.json").read_bytes())
        self.assertEqual(staged["extensions"][key]["mcp_runtimes"]["dependencySource"], "bundled")

    def test_flat_source_preserves_the_authoring_format(self):
        plugin = {"id": "example", "mcp_runtimes": self.lock, "tools": ["search"]}
        (self.source / "plugin.json").write_text(json.dumps(plugin))
        self.assertEqual(bundler.stage(self.root, self.selector, self.output, self.archives), 1)
        staged = json.loads((self.output / "plugin.json").read_bytes())
        self.assertEqual(staged["mcp_runtimes"].pop("dependencySource"), "bundled")
        self.assertEqual(staged, plugin)

    def test_flat_servers_stage_only_their_local_locks(self):
        plugin = {"id": "example", "servers": {
            "public": {"mcp_url": "https://example.org/mcp", "auth": None},
            "one": {"mcp_runtimes": self.lock}, "two": {"mcp_runtimes": self.lock},
        }}
        (self.source / "plugin.json").write_text(json.dumps(plugin))
        self.assertEqual(bundler.stage(self.root, self.selector, self.output, self.archives), 1)
        staged = json.loads((self.output / "plugin.json").read_bytes())
        for key in ("one", "two"):
            self.assertEqual(staged["servers"][key]["mcp_runtimes"].pop("dependencySource"), "bundled")
        self.assertEqual(staged, plugin)

    def test_unified_runtime_preserves_remote_account(self):
        plugin = {"id": "example", "servers": {
            "remote": {"url": "https://example.org/mcp", "urlType": "mcp", "auth": "oauth"},
            "local": {"command": "./server/start.js", "runtime": self.lock},
        }}
        (self.source / "plugin.json").write_text(json.dumps(plugin))
        self.assertEqual(bundler.stage(self.root, self.selector, self.output, self.archives), 1)
        staged = json.loads((self.output / "plugin.json").read_bytes())
        self.assertEqual(staged["servers"]["local"]["runtime"].pop("dependencySource"), "bundled")
        self.assertEqual(staged, plugin)

    def test_invalid_archive_leaves_no_output(self):
        self.archive.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            bundler.stage(self.root, self.selector, self.output, self.archives)
        self.assertFalse(self.output.exists())
        self.archive.unlink()
        with self.assertRaises(FileNotFoundError):
            bundler.stage(self.root, self.selector, self.output, self.archives)
        self.assertFalse(self.output.exists())

    def test_registry_paths_are_fixed(self):
        url = bundler.registry_url("node", self.lock["dependencies"][0], {})
        self.assertEqual(
            url, "https://registry.npmjs.org/@demo/example/-/example-1.2.3.tgz"
        )
        with self.assertRaises(ValueError):
            bundler.registry_url("python", {}, {"wheel": "https://example.com/a.whl"})
        with self.assertRaises(ValueError):
            bundler.stage(self.root, "../outside", self.output, self.archives)


if __name__ == "__main__":
    unittest.main()
