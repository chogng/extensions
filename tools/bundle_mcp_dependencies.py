"""Stage an unsigned offline copy of a validated plugin with MCP runtime locks."""

import argparse
import hashlib
import json
import re
import shutil
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_FILE = 16 * 1024 * 1024
MAX_TOTAL = 256 * 1024 * 1024
DIRECTORY = "mcp-dependencies"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("dependency registry redirects are disabled")


def registry_url(kind, dep, artifact):
    if kind == "python":
        wheel = artifact["wheel"]
        if not re.fullmatch(
            r"[a-f0-9]{2}/[a-f0-9]{2}/[a-f0-9]{60}/[\w.-]+\.whl", wheel, re.ASCII
        ):
            raise ValueError("invalid PyPI wheel path")
        return f"https://files.pythonhosted.org/packages/{wheel}"
    name, version = dep["name"], dep["version"]
    if not re.fullmatch(r"(?:@[a-z0-9][a-z0-9._-]*/)?[a-z0-9][a-z0-9._-]*", name):
        raise ValueError("invalid npm name")
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?", version):
        raise ValueError("invalid npm version")
    return f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-{version}.tgz"


def archive_bytes(kind, dep, artifact, filename, archives):
    if archives is None:
        url = registry_url(kind, dep, artifact)
        with urllib.request.build_opener(NoRedirect).open(url, timeout=60) as response:
            data = response.read(MAX_FILE + 1)
    else:
        with (archives / filename).open("rb") as source:
            data = source.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise ValueError(f"{filename} exceeds the 16 MiB package file limit")
    if hashlib.sha256(data).hexdigest() != artifact["sha256"]:
        raise ValueError(f"SHA-256 mismatch for {filename}")
    return data


def runtime_locks(root, selector, payload):
    path = payload / "plugin.json"
    if path.is_file():
        plugin = json.loads(path.read_bytes())
        if "id" in plugin:
            listing = plugin
        else:
            extensions = plugin.get("extensions", {})
            listing = extensions.get("io.github.chogng.extensions") or extensions.get("io.github.chogng.ash", {})
        for server in [listing, *listing.get("servers", {}).values()]:
            runtime = server.get("runtime", server.get("mcp_runtimes"))
            if runtime is not None:
                yield path, plugin, runtime
        for runtime in listing.get("mcpRuntimes", {}).values():
            yield path, plugin, runtime
        return
    catalog = json.loads((root / "catalog" / f"{selector}.json").read_bytes())
    for capability in catalog["capabilities"]:
        if capability["kind"] != "mcp":
            continue
        path = (payload / capability["path"]).resolve()
        if not path.is_relative_to(payload.resolve()):
            raise ValueError("MCP definition outside the package")
        definition = json.loads(path.read_bytes())
        if definition["transport"] == "stdio" and definition.get("runtime"):
            yield path, definition, definition["runtime"]


def stage(root, selector, output, archives):
    if not re.fullmatch(
        r"plugins/[a-z0-9][a-z0-9.-]*/[0-9][\w.+-]*", selector, re.ASCII
    ):
        raise ValueError("expected a release selector such as plugins/docs/0.6.0")
    source = root / "src" / selector
    if (
        output.exists()
        or output.is_symlink()
        or output.resolve().is_relative_to(source.resolve())
    ):
        raise ValueError("choose a new output directory outside the input payload")
    if source.is_symlink() or any(p.is_symlink() for p in source.rglob("*")):
        raise ValueError("package links are unsupported")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as staging:
        payload = Path(staging) / "payload"
        shutil.copytree(source, payload)
        bundle = payload / DIRECTORY
        bundle.mkdir()
        total = sum(p.stat().st_size for p in payload.rglob("*") if p.is_file())
        names = set()
        for path, definition, runtime in runtime_locks(root, selector, payload):
            kind = runtime["type"]
            extension = {"python": "whl", "node": "tgz"}[kind]
            for dep in runtime["dependencies"]:
                for artifact in dep["artifacts"]:
                    digest = artifact["sha256"]
                    if not re.fullmatch("[0-9a-f]{64}", digest):
                        raise ValueError("invalid dependency digest")
                    name = f"{digest}.{extension}"
                    if name in names:
                        continue
                    data = archive_bytes(kind, dep, artifact, name, archives)
                    total += len(data)
                    if total > MAX_TOTAL:
                        raise ValueError("offline payload exceeds 256 MiB")
                    (bundle / name).write_bytes(data)
                    names.add(name)
            runtime["dependencySource"] = "bundled"
            encoded = (
                json.dumps(definition, indent=2, ensure_ascii=False) + "\n"
            ).encode()
            total += len(encoded) - path.stat().st_size
            if len(encoded) > (1024 * 1024 if path.name == "plugin.json" else 65536) or total > MAX_TOTAL:
                raise ValueError("offline definition or payload exceeds its size limit")
            path.write_bytes(encoded)
        if not names:
            raise ValueError("no locked MCP dependencies to bundle")
        payload.rename(output)
    return len(names)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("selector")
    parser.add_argument("output", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--download", action="store_true", help="fetch pinned files from PyPI and npm"
    )
    mode.add_argument(
        "--archives", type=Path, help="use a local mcp-dependencies directory only"
    )
    args = parser.parse_args()
    try:
        count = stage(ROOT, args.selector, args.output, args.archives)
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))
    print(f"Staged {count} pinned archives in {args.output} for review before signing.")


if __name__ == "__main__":
    main()
