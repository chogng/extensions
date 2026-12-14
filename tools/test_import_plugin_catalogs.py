import json
import tempfile
import unittest
from pathlib import Path

import import_plugin_catalogs as importer


class SourceFixture:
    def __init__(self, root):
        self.root = root
        self.requests = []

    def checkout(self, url, commit, paths):
        self.requests.append((url, commit, paths))
        for path in paths:
            importer.ensure_tree(self.root / path)
        return self.root


class CatalogImportsTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = {
            "name": "example-official", "displayName": "Example official",
            "repository": "https://github.com/example/plugins.git",
            "commit": "a" * 40, "catalog": ".agents/plugins/marketplace.json",
        }
        self.spec = {
            "plugin": "demo", "skill": "review", "packageName": "example-demo-review",
            "version": "1.0.0", "licensePath": "plugins/demo/LICENSE",
        }
        upstream = self.root / "upstream"
        skill = upstream / "plugins/demo/skills/review"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: review\n---\nReview code.\n")
        (skill / "assets").mkdir()
        (skill / "assets/reference.txt").write_text("Supporting content\n")
        (upstream / "plugins/demo/LICENSE").write_text("MIT License\nCopyright Example\n")
        self.git = SourceFixture(upstream)
        revocations = self.root / "registry/revocations"
        revocations.mkdir(parents=True)
        (revocations / "revocations.json").write_text(json.dumps({"schemaVersion": 1, "revoked": []}))

    def prepare(self, entry=None):
        return importer.prepare_import(
            self.root / "staging", "example", self.source, self.spec,
            entry or {"name": "demo", "source": {"source": "local", "path": "./plugins/demo"}},
            self.git,
        )

    def test_import_preserves_skill_supporting_files_license_and_exact_source_pins(self):
        payload = self.prepare()
        staging = self.root / "staging"
        manifest = json.loads((staging / payload / "plugin.json").read_text())
        self.assertEqual(manifest["extensions"]["io.github.chogng.extensions"]["source"], "thirdParty")
        self.assertNotIn("license", manifest)
        self.assertEqual(manifest["name"], "example-demo-review")
        self.assertNotIn("capabilities", manifest["extensions"]["io.github.chogng.extensions"])
        self.assertEqual((staging / payload / "skills/review/assets/reference.txt").read_bytes(), b"Supporting content\n")
        self.assertEqual((staging / payload / "LICENSE").read_bytes(), b"MIT License\nCopyright Example\n")
        provenance = json.loads((staging / payload / "SOURCE.json").read_text())
        self.assertEqual(provenance["commit"], "a" * 40)
        self.assertEqual(provenance["catalogCommit"], "a" * 40)
        self.assertEqual(provenance["skillPath"], "plugins/demo/skills/review")
        self.assertEqual(self.git.requests, [(self.source["repository"], "a" * 40, ["plugins/demo/skills/review", "plugins/demo/LICENSE"])])

    def test_claude_string_and_grok_local_catalog_sources_share_exact_resolution(self):
        expected = (self.source["repository"], "a" * 40, "plugins/demo")
        for location in ["./plugins/demo", {"type": "local", "path": "./plugins/demo"}, {"source": "local", "path": "./plugins/demo"}]:
            self.assertEqual(importer.plugin_location({"source": location}, self.source), expected)

    def test_remote_source_uses_catalog_commit_pin_instead_of_moving_ref(self):
        entry = {"source": {"source": "git-subdir", "url": "https://github.com/vendor/skills.git", "sha": "b" * 40, "ref": "main", "path": "plugins/demo"}}
        self.assertEqual(importer.plugin_location(entry, self.source), ("https://github.com/vendor/skills.git", "b" * 40, "plugins/demo"))
        del entry["source"]["sha"]
        with self.assertRaises(KeyError):
            importer.plugin_location(entry, self.source)

    def test_rerun_retains_identical_bytes_and_rejects_changed_published_payload(self):
        package = self.prepare()
        repository = self.root / "registry"
        repository.mkdir(exist_ok=True)
        self.assertEqual(importer.install_imports(repository, self.root / "staging", [package]), 1)
        self.assertEqual(importer.install_imports(repository, self.root / "staging", [package]), 0)
        payload = package
        original = repository / payload / "skills/review/SKILL.md"
        original.write_text("Existing published content\n")
        with self.assertRaisesRegex(ValueError, "different bytes"):
            importer.install_imports(repository, self.root / "staging", [package])
        self.assertEqual(original.read_text(), "Existing published content\n")

    def test_rerun_preserves_legacy_catalog_and_still_checks_license_file(self):
        payload = self.prepare()
        repository = self.root / "registry"

        def install():
            return importer.install_imports(repository, self.root / "staging", [payload])

        self.assertEqual(install(), 1)
        published = repository / "catalog/skills/example-demo-review/1.0.0.json"
        published.parent.mkdir(parents=True)
        package = repository / payload
        listing = json.loads((package / "plugin.json").read_bytes())["extensions"]["io.github.chogng.extensions"]
        (package / "plugin.json").unlink()
        (package / "skills/review").rename(package / "skill")
        legacy = {"id": "example/example-demo-review", "version": "1.0.0", "license": "MIT", "displayName": listing["displayName"]}
        original = importer.json_bytes(legacy)
        published.write_bytes(original)
        self.assertEqual(install(), 0)
        self.assertEqual(published.read_bytes(), original)

        published.write_bytes(importer.json_bytes({**legacy, "displayName": "Changed"}))
        with self.assertRaisesRegex(ValueError, "different bytes"):
            install()
        published.write_bytes(original)
        (self.root / "staging" / payload / "LICENSE").write_text("Different terms")
        with self.assertRaisesRegex(ValueError, "different bytes"):
            install()

    def test_no_overwrite_conflict_is_detected_before_any_package_is_written(self):
        package = self.prepare()
        self.spec["packageName"] = "other-review"
        second = self.prepare()
        repository = self.root / "registry"
        (repository / second / "plugin.json").parent.mkdir(parents=True)
        (repository / second / "plugin.json").write_text("Existing catalog\n")
        with self.assertRaisesRegex(ValueError, "different bytes"):
            importer.install_imports(repository, self.root / "staging", [package, second])
        self.assertFalse((repository / package).exists())

    def test_removed_revoked_version_is_rejected_before_any_import_is_written(self):
        package = self.prepare()
        self.spec["packageName"] = "other-review"
        other = self.prepare()
        repository = self.root / "registry"
        tombstones = {"schemaVersion": 1, "revoked": [{
            "id": "example/example-demo-review", "version": "1.0.0",
            "digest": "sha256:" + "a" * 64,
        }]}
        (repository / "revocations/revocations.json").write_text(json.dumps(tombstones))
        with self.assertRaisesRegex(ValueError, "revoked"):
            importer.install_imports(repository, self.root / "staging", [other, package])
        for payload in [package, other]:
            self.assertFalse((repository / payload).exists())

    def test_new_version_of_a_revoked_package_can_be_imported(self):
        self.spec["version"] = "2.0.0"
        package = self.prepare()
        repository = self.root / "registry"
        tombstones = {"schemaVersion": 1, "revoked": [{
            "id": "example/example-demo-review", "version": "1.0.0",
            "digest": "sha256:" + "a" * 64,
        }]}
        (repository / "revocations/revocations.json").write_text(json.dumps(tombstones))
        self.assertEqual(importer.install_imports(repository, self.root / "staging", [package]), 1)

    def test_invalid_paths_commits_and_repositories_are_rejected_before_fetch(self):
        for path in ["../secret", "/absolute", "a/../b", "a//b", "a\\b", "a/./b"]:
            with self.assertRaises(ValueError):
                importer.relative_path(path)
        for commit in ["main", "a" * 39, "A" * 40]:
            with self.assertRaises(ValueError):
                importer.commit_id(commit)
        for url in ["file:///tmp/repo", "https://user@github.com/example/plugins", "https://github.com/example/plugins?token=x", "https://elsewhere.example/repo"]:
            with self.assertRaises(ValueError):
                importer.repository_url(url)

    def test_symlink_and_missing_license_cannot_enter_imported_payload(self):
        skill = self.git.root / "plugins/demo/skills/review"
        (skill / "link").symlink_to(self.git.root / "plugins/demo/LICENSE")
        with self.assertRaisesRegex(ValueError, "symlinks"):
            self.prepare()
        (skill / "link").unlink()
        (self.git.root / "plugins/demo/LICENSE").unlink()
        with self.assertRaisesRegex(ValueError, "regular file"):
            self.prepare()


if __name__ == "__main__":
    unittest.main()
