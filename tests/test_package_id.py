import json
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def resolve(manifest):
    return subprocess.run(
        ["jq", "-er", "--slurpfile", "owners", "policy/plugin-owners.json",
         "-f", "tools/package-id.jq"],
        cwd=ROOT, input=json.dumps(manifest), text=True, capture_output=True,
    )


class PackageIdTest(unittest.TestCase):
    def test_release_paths(self):
        for manifest, expected in [
            ({"id": "marketplace/example"}, "marketplace/example"),
            ({"id": "github"}, "ash/github"),
            ({"name": "example", "extensions": {
                "io.github.chogng.extensions": {"publisher": "marketplace"},
            }}, "marketplace/example"),
            ({"name": "github", "extensions": {
                "io.github.chogng.ash": {"id": "ash/github"},
            }}, "ash/github"),
            ({"name": "science"}, "ash/science"),
        ]:
            with self.subTest(manifest=manifest):
                result = resolve(manifest)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), expected)

    def test_unknown_owner_stops_publication(self):
        result = resolve({"name": "unregistered-example"})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unregistered plugin", result.stderr)
