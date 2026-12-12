"""Run the tests owned by one plugin, separately from validation and publication."""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("version", nargs="?", help="default: all non-revoked versions")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", args.name):
        parser.error("invalid plugin name")
    suite = ROOT / "tests/plugins" / args.name
    tests = [(sys.executable, suite / "test.py"), ("node", suite / "test.mjs")]
    tests = [(runtime, test) for runtime, test in tests if test.is_file()]
    if not tests:
        parser.error(f"no tests found in {suite}")
    revoked = {
        (entry["id"], entry["version"])
        for entry in json.loads((ROOT / "revocations/revocations.json").read_bytes())["revoked"]
    }
    manifests = sorted((ROOT / "catalog/plugins" / args.name).glob("*.json"))
    if args.version:
        manifests = [path for path in manifests if path.stem == args.version]
        if not manifests:
            parser.error("unknown plugin version")
    for path in manifests:
        manifest = json.loads(path.read_bytes())
        if (manifest["id"], path.stem) in revoked:
            if args.version:
                parser.error("plugin version is revoked")
            continue
        print(f"Testing {args.name}@{path.stem}", flush=True)
        for runtime, test in tests:
            subprocess.run([runtime, test, path.stem], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
