"""Choose CI jobs from committed paths. Unknown shared changes take the full path."""

import json
import subprocess
import sys
from pathlib import Path


def plan(paths, suites):
    full = paths is None
    web = False
    registry = "none"
    plugins = set()
    for path in paths or ():
        if path.startswith(("src/", "catalog/")):
            if path.startswith(("src/languages/", "catalog/languages/")) or (
                path.startswith("src/plugins/") and path.endswith("/plugin.json")
            ):
                # Language names must agree with unchanged packages in the signed index.
                registry = "all"
            elif registry == "none":
                registry = "changed"
        elif path.startswith("site/") or path in {"package.json", "package-lock.json"}:
            web = True
        elif path in {"publishing.md", "marketplace-distribution-api-v1.md"}:
            continue
        elif not path.startswith(("tests/plugins/", "imports/")):
            full = True
        if path.startswith(("src/plugins/", "catalog/plugins/", "tests/plugins/")):
            plugins.add(path.split("/")[2])
    return {
        "full": full,
        "web": full or web,
        "registry": "all" if full else registry,
        "plugins": sorted(suites if full else plugins & suites),
    }


def main():
    paths = None
    if len(sys.argv) > 1:
        diff = subprocess.check_output([
            "git", "diff", "--name-only", "--no-renames", "-z", f"{sys.argv[1]}...HEAD", "--"
        ])
        paths = diff.decode().split("\0")[:-1]
    suites = {
        test.parent.name
        for name in ("test.py", "test.mjs")
        for test in Path("tests/plugins").glob(f"*/{name}")
    }
    for key, value in plan(paths, suites).items():
        print(f"{key}={json.dumps(value)}" if not isinstance(value, str) else f"{key}={value}")


if __name__ == "__main__":
    main()
