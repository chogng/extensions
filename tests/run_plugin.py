"""Run the tests owned by one plugin, separately from validation and publication."""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from release import release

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
    versions = sorted(path.name for path in (ROOT / "src/plugins" / args.name).iterdir() if path.is_dir())
    if args.version:
        if args.version not in versions:
            parser.error("unknown plugin version")
        versions = [args.version]
    for version in versions:
        identity = release(ROOT / "src/plugins" / args.name / version)["id"]
        if (identity, version) in revoked:
            if args.version:
                parser.error("plugin version is revoked")
            continue
        print(f"Testing {args.name}@{version}", flush=True)
        for runtime, test in tests:
            subprocess.run([runtime, test, version], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
