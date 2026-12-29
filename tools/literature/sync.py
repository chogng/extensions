"""Keep the read-only MCP adapter identical in independently installable releases."""

import argparse
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RELEASES = (
    "arxiv/0.2.0", "biorxiv/0.1.0", "chembl/0.1.0", "clinical-trials/0.1.0",
    "crossref/0.2.0", "geo/0.1.0", "openalex/0.2.1", "pdb/0.1.0",
    "pride/0.1.0", "pubmed/0.2.0", "uniprot/0.1.0", "unpaywall/0.2.0",
)


def sync(check):
    adapter = (HERE / "literature_mcp.py").read_bytes()
    for release in RELEASES:
        package = Path("src/plugins") / release
        target = ROOT / package / "server/literature_mcp.py"
        if target.exists() and target.read_bytes() == adapter:
            continue
        if check:
            raise ValueError(f"Shared adapter out of sync in {release}")
        tracked = subprocess.check_output(["git", "ls-tree", "HEAD", "--", package], cwd=ROOT)
        if tracked or (ROOT / "catalog/plugins" / (release + ".json")).exists():
            raise ValueError(f"Cannot update committed release {release}")
        target.write_bytes(adapter)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check copies without writing any files.")
    sync(parser.parse_args().check)
