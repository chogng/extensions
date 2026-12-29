"""Keep the read-only MCP adapter identical in independently installable releases."""

import argparse
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RELEASES = (
    "arxiv/0.3.0", "biomart/0.1.0", "biorxiv/0.2.0",
    "cancer-models/0.1.0", "cellguide/0.1.0", "chembl/0.2.0",
    "chemistry/0.1.0", "clinical-genomics/0.1.0", "clinical-trials/0.2.0",
    "drug-regulatory/0.1.0", "expression/0.1.0", "genes-ontologies/0.1.0",
    "genomes/0.1.0", "geo/0.2.0", "human-genetics/0.1.0",
    "omics-archives/0.1.0", "openalex/0.3.0", "pdb/0.2.0",
    "pride/0.2.0", "protein-annotation/0.1.0", "pubmed/0.3.0",
    "regulation/0.1.0", "research-resources/0.1.0", "rna/0.1.0",
    "structures-interactions/0.1.0", "uniprot/0.2.0", "variants/0.1.0",
    "zinc/0.1.0",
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
