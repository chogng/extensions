"""Copy the shared adapter into unpublished, independently installable packages."""

from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for release in ("docs/0.14.0", "sheets/0.8.0", "slides/0.8.0"):
    package = ROOT / "src/plugins" / release
    target = package / "server/preview.mjs"
    adapter = (HERE / "preview.mjs").read_bytes()
    if target.exists() and target.read_bytes() == adapter:
        continue
    tracked = subprocess.check_output(
        ["git", "ls-tree", "HEAD", "--", str(package.relative_to(ROOT))], cwd=ROOT
    )
    if tracked or (ROOT / "catalog/plugins" / (release + ".json")).exists():
        raise ValueError(f"Cannot update published release {release}")
    target.write_bytes(adapter)
    target.chmod(0o755)
