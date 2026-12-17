import json
import shutil
import tempfile
import unittest
from pathlib import Path

from tools.update_npm_dependencies import ROOT, update


class NpmUpdateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.base = self.root / "src/plugins/sample"
        self.old = self.base / "1.0.9"
        (self.old / "server").mkdir(parents=True)
        self.revocations = self.root / "revocations/revocations.json"
        self.revocations.parent.mkdir()
        self.revocations.write_text('{"revoked":[]}')
        self.rule = {"server": "mcp", "versioning": "upstream", "package": "@test/sample", "node": ">=20",
                     "bin": {"sample": "cli.js"}, "license": "MIT"}
        self.metadata = {"name": "@test/sample", "version": "1.0.10", "engines": {"node": ">=20"},
                         "bin": {"sample": "cli.js"}, "license": "MIT"}
        (self.old / "plugin.json").write_text(json.dumps({
            "name": "sample", "version": "1.0.9",
            "extensions": {"io.github.chogng.extensions": {
                "publisher": "test", "source": "thirdParty", "packageType": "plugin"
            }}
        }))
        (self.old / "mcp.json").write_text(json.dumps({
            "mcpServers": {"mcp": {"type": "stdio", "command": "./server/sample"}}
        }))
        self.launcher = self.old / "server/sample"
        self.launcher.write_bytes(b'"@test/sample@1.0.9"')
        self.launcher.chmod(0o755)
        (self.old / "README.md").write_bytes(b"`1.0.9` @test/sample@1.0.9")

    def run_update(self, write=True, **changes):
        return update(self.root, "test/sample", self.rule, self.metadata | changes, write)

    def test_flat_plugin_uses_registered_owner_and_retains_server_id(self):
        (self.root / "policy").mkdir()
        (self.root / "policy/plugin-owners.json").write_text('{"sample":{"publisher":"test","source":"thirdParty"}}')
        manifest = {"id": "sample", "name": "Sample", "version": "1.0.9", "type": "plugin",
                    "permissions": [{"type": "process", "executable": "server/sample"},
                                    {"type": "network", "hosts": ["example.org"]}],
                    "mcp_id": "mcp",
                    "mcp_command": "./server/sample", "mcp_url": None}
        (self.old / "mcp.json").unlink()
        (self.old / "plugin.json").write_text(json.dumps(manifest))
        self.rule["versioning"] = "patch"
        self.assertTrue(self.run_update(version="2.0.0"))
        updated = json.loads((self.base / "1.0.10/plugin.json").read_bytes())
        self.assertEqual(updated["name"], "sample")
        self.assertEqual(updated["displayName"], "Sample")
        self.assertEqual(updated["$schema"], "https://agent-plugins.org/schemas/1.1.0/plugin.schema.json")
        config = json.loads((self.base / "1.0.10/mcp.json").read_bytes())
        self.assertEqual(config["$schema"], "https://agent-plugins.org/schemas/1.1.0/mcp.schema.json")
        self.assertEqual(config["mcpServers"]["mcp"]["command"], "./server/sample")
        self.assertEqual(updated["extensions"]["io.github.chogng.ash"]["permissions"],
                         [{"type": "network", "hosts": ["example.org"]}])
        self.assertNotIn("mcp_id", updated)
        self.assertNotIn("updated_at", updated)
        self.assertNotIn("source", updated)
        self.assertEqual((self.base / "1.0.10/server/sample").read_bytes(), b'"@test/sample@2.0.0"')
        with self.assertRaises(ValueError):
            update(self.root, "other/sample", self.rule, self.metadata)

    def test_cli_plugin_updates_launcher_and_bundled_skill(self):
        base = self.root / "src/plugins/playwright-cli"
        shutil.copytree(ROOT / "src/plugins/playwright-cli/0.1.26", base / "0.1.26")
        rule = json.loads((ROOT / "policy/npm-dependencies.json").read_bytes())["ash/playwright-cli"]
        metadata = {"name": rule["package"], "engines": {"node": rule["node"]},
                    "bin": rule["bin"], "license": rule["license"], "version": "0.1.27"}
        self.assertTrue(update(self.root, "ash/playwright-cli", rule, metadata, True))
        for path in ("cli/playwright-cli.cjs", "skills/playwright/SKILL.md", "README.md"):
            self.assertIn(b"@playwright/cli@0.1.27", (base / "0.1.27" / path).read_bytes())
        self.assertFalse(update(self.root, "ash/playwright-cli", rule, metadata, True))
        with self.assertRaises(ValueError):
            update(self.root, "ash/playwright-cli", rule | {"cli": "missing"}, metadata)

    def test_skill_versions_follow_the_local_patch_sequence(self):
        base = self.root / "src/skills/playwright"
        shutil.copytree(ROOT / "src/skills/playwright/1.0.6", base / "1.0.6")
        rule = {
            "package": "@playwright/cli", "versioning": "patch",
            "script": "skills/playwright/scripts/playwright_cli.cjs",
            "bin": {"playwright-cli": "playwright-cli.js"}, "node": ">=20", "license": "Apache-2.0",
        }
        metadata = {"name": rule["package"], "engines": {"node": rule["node"]},
                    "bin": rule["bin"], "license": rule["license"], "version": "0.1.27"}
        self.assertTrue(update(self.root, "ash/playwright", rule, metadata, True))
        dest = base / "1.0.7"
        manifest = json.loads((dest / "plugin.json").read_bytes())
        self.assertEqual(manifest["version"], "1.0.7")
        self.assertEqual(manifest["$schema"], "https://agent-plugins.org/schemas/1.1.0/plugin.schema.json")
        self.assertIn("displayName", manifest)
        self.assertNotIn("displayName", manifest["extensions"]["io.github.chogng.extensions"])
        for path in (rule["script"], "skills/playwright/SKILL.md", "README.md"):
            self.assertIn(b"@playwright/cli@0.1.27", (dest / path).read_bytes())
            self.assertIn(b"@playwright/cli@0.1.26", (base / "1.0.6" / path).read_bytes())
        self.assertFalse(update(self.root, "ash/playwright", rule, metadata, True))
        metadata["version"] = "0.1.28"
        rule["script"] = "../outside.cjs"
        with self.assertRaises(ValueError):
            update(self.root, "ash/playwright", rule, metadata, True)

    def test_append_and_repeat(self):
        dest = self.base / "1.0.10"
        self.assertTrue(self.run_update(write=False))
        self.assertFalse(dest.exists())
        self.assertTrue(self.run_update())
        self.assertEqual(json.loads((dest / "plugin.json").read_bytes())["version"], dest.name)
        self.assertEqual((dest / "server/sample").read_bytes(), b'"@test/sample@1.0.10"')
        self.assertEqual((dest / "server/sample").stat().st_mode, self.launcher.stat().st_mode)
        self.assertEqual((dest / "README.md").read_bytes(), b"`1.0.10` @test/sample@1.0.10")
        self.assertEqual(self.launcher.read_bytes(), b'"@test/sample@1.0.9"')
        self.assertFalse(self.run_update())
        self.assertFalse(self.run_update(version="1.0.8"))

    def test_reject_unreviewed_changes(self):
        for change in ({"version": "1.1.0-beta"}, {"version": "../bad"}, {"name": "other"},
                       {"engines": {"node": ">=22"}}, {"bin": {}}, {"license": "other"},
                       {"deprecated": "unsupported"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.run_update(**change)
        self.launcher.write_bytes(b'"@test/sample@latest"')
        with self.assertRaises(ValueError):
            self.run_update()

    def test_revocations_and_archive(self):
        for version in ("1.0.9", "1.0.10"):
            self.revocations.write_text(json.dumps({"revoked": [{"id": "test/sample", "version": version}]}))
            with self.assertRaises(ValueError):
                self.run_update()
        self.revocations.write_text('{"revoked":[]}')
        archive = self.root / "catalog/plugins/sample/1.0.10.json"
        archive.parent.mkdir(parents=True)
        archive.touch()
        with self.assertRaises(FileExistsError):
            self.run_update()
