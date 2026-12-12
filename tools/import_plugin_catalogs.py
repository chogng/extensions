#!/usr/bin/env python3
"""Import reviewed skills from pinned plugin catalogs into the signed registry."""

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", value):
        raise ValueError(f"invalid import identifier: {value!r}")
    return value


def relative_path(value):
    if not isinstance(value, str):
        raise ValueError("source path must be a string")
    value = value.removeprefix("./")
    if not value or "\\" in value or "\0" in value:
        raise ValueError("source path must be a relative POSIX path")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in ("", ".", "..") for part in value.split("/")):
        raise ValueError(f"source path escapes its repository: {value}")
    return value


def commit_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{40}", value):
        raise ValueError("imports require an exact 40-character Git commit")
    return value


def repository_url(value):
    url = urlsplit(value)
    if url.scheme != "https" or url.netloc != "github.com" or url.query or url.fragment:
        raise ValueError("imports require a public HTTPS GitHub repository URL")
    parts = url.path.removeprefix("/").removesuffix(".git").split("/")
    if len(parts) != 2 or any(not re.fullmatch(r"[A-Za-z0-9_.-]+", part) for part in parts):
        raise ValueError("invalid GitHub repository URL")
    return value


class GitSources:
    """Read only exact source commits; never execute plugin setup or Git hooks."""

    def __init__(self, cache):
        self.cache = cache
        self.repositories = {}

    def checkout(self, url, commit, paths):
        key = (repository_url(url), commit_id(commit))
        root = self.repositories.get(key)
        if root is None:
            root = self.cache / str(len(self.repositories))
            self.git("init", "--quiet", str(root))
            self.git("remote", "add", "origin", url, cwd=root)
            self.git("fetch", "--quiet", "--depth=1", "--filter=blob:none", "origin", commit, cwd=root)
            actual = self.git("rev-parse", "FETCH_HEAD", cwd=root).strip()
            if actual != commit:
                raise ValueError("downloaded repository does not match the pinned commit")
            self.repositories[key] = root
        for path in paths:
            path = relative_path(path)
            self.git("checkout", commit, "--", path, cwd=root)
            ensure_tree(root / path)
        return root

    @staticmethod
    def git(*arguments, cwd=None):
        result = subprocess.run(
            ["git", "-c", f"core.hooksPath={os.devnull}", "-c", "protocol.file.allow=never", *arguments],
            cwd=cwd, capture_output=True, text=True, timeout=180, check=True,
        )
        return result.stdout


def ensure_tree(path):
    if path.is_symlink():
        raise ValueError(f"source symlinks are not importable: {path}")
    if path.is_file():
        if path.stat().st_size > 16 * 1024 * 1024:
            raise ValueError(f"source file exceeds the package size limit: {path}")
        return
    if not path.is_dir():
        raise ValueError(f"source is not a regular file or directory: {path}")
    for entry in path.iterdir():
        ensure_tree(entry)


def plugin_location(entry, source):
    location = entry["source"]
    if isinstance(location, str):
        return source["repository"], source["commit"], relative_path(location)
    kind = location.get("source", location.get("type"))
    if kind == "local":
        return source["repository"], source["commit"], relative_path(location["path"])
    if kind in ("url", "git-subdir"):
        # A catalog's moving ref must never replace its exact source pin.
        path = location.get("path")
        return repository_url(location["url"]), commit_id(location["sha"]), relative_path(path) if path not in (None, ".", "./") else ""
    raise ValueError(f"unsupported plugin source: {kind}")


def json_bytes(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode()


def prepare_import(staging, publisher, source, spec, entry, git_sources):
    name = identifier(spec["packageName"])
    skill = identifier(spec["skill"])
    plugin = identifier(spec["plugin"])
    version = spec["version"]
    # The Rust validator owns SemVer and package schema validation; this boundary
    # only prevents the version from introducing filesystem components.
    relative_path(version)
    url, commit, plugin_path = plugin_location(entry, source)
    skill_path = "/".join(part for part in (plugin_path, "skills", skill) if part)
    license_path = relative_path(spec["licensePath"])
    checkout = git_sources.checkout(url, commit, [skill_path, license_path])
    skill_root = checkout / skill_path
    if not (skill_root / "SKILL.md").is_file():
        raise ValueError(f"{plugin} does not contain the selected skill {skill}")
    license_bytes = (checkout / license_path).read_bytes()
    if not license_bytes.strip():
        raise ValueError("upstream license is empty")
    family = Path("skills") / name
    package = staging / "src" / family / version
    package.mkdir(parents=True)
    shutil.copytree(skill_root, package / "skill")
    (package / "LICENSE").write_bytes(license_bytes)
    provenance = {
        "catalogName": source["name"],
        "catalogRepository": source["repository"],
        "catalogCommit": source["commit"],
        "catalogPath": source["catalog"],
        "plugin": plugin,
        "repository": url,
        "commit": commit,
        "skillPath": skill_path,
        "licensePath": license_path,
    }
    (package / "SOURCE.json").write_bytes(json_bytes(provenance))
    display = f"{source['displayName']} · {plugin} · {skill}"
    readme = f"# {display}\n\nImported skill from `{source['name']}`.\n\nThe signed package contains this skill and its supporting files, not the full upstream plugin. Other skills, commands, hooks, MCP connections, and product-specific login flows are not installed by this package.\n\n## Source\n\n- Catalog: {source['repository']} at `{source['commit']}`\n- Plugin: `{plugin}`\n- Skill: `{skill}`\n- Source repository: {url}\n- Source commit: `{commit}`\n- Source path: `{skill_path}`\n\nThe directory's official status does not make every listed plugin first-party. This republished package is marked `thirdParty`; its original license is retained in `LICENSE`. Full source pins are recorded in `SOURCE.json`.\n"
    (package / "README.md").write_text(readme, encoding="utf-8")
    manifest = {
        "schemaVersion": 2, "packageType": "skill", "source": "thirdParty",
        "id": f"{publisher}/{name}", "version": version, "displayName": display,
        "description": f"{source['displayName']} / {plugin}: {skill}. Imported from an exact upstream commit; includes only this skill and its supporting files.",
        "capabilities": [{"kind": "skill", "id": skill, "path": "skill"}],
    }
    catalog = staging / "catalog" / family / f"{version}.json"
    catalog.parent.mkdir(parents=True, exist_ok=True)
    catalog.write_bytes(json_bytes(manifest))
    return package.relative_to(staging), catalog.relative_to(staging)


def same_tree(left, right):
    ensure_tree(right)
    left_files = {path.relative_to(left) for path in left.rglob("*") if path.is_file()}
    right_files = {path.relative_to(right) for path in right.rglob("*") if path.is_file()}
    return left_files == right_files and all(
        (left / path).read_bytes() == (right / path).read_bytes()
        and (left / path).stat().st_mode & 0o111 == (right / path).stat().st_mode & 0o111
        for path in left_files
    )


def same_catalog(generated, published):
    expected = generated.read_bytes()
    existing = published.read_bytes()
    if existing == expected:
        return True
    # Replaying an old import must preserve its original catalog bytes. Only the
    # retired top-level field may differ, and same_tree still compares LICENSE.
    try:
        legacy = json.loads(existing)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False
    if not isinstance(legacy, dict) or json_bytes(legacy) != existing:
        return False
    return isinstance(legacy.pop("license", None), str) and json_bytes(legacy) == expected


def install_imports(repository, staging, packages):
    revocations = json.loads((repository / "revocations/revocations.json").read_text(encoding="utf-8"))
    revoked = {(entry["id"], entry["version"]) for entry in revocations["revoked"]}
    pending = []
    for payload, catalog in packages:
        manifest = json.loads((staging / catalog).read_text(encoding="utf-8"))
        # Removal does not free an identity: consumers retain exact revocations
        # even when the original payload and catalog paths no longer exist.
        if (manifest["id"], manifest["version"]) in revoked:
            raise ValueError(f"{manifest['id']}@{manifest['version']} is revoked; choose a new package version")
        destination = repository / payload
        destination_catalog = repository / catalog
        if destination.exists() or destination_catalog.exists():
            if (
                destination.is_dir() and destination_catalog.is_file()
                and same_tree(staging / payload, destination)
                and same_catalog(staging / catalog, destination_catalog)
            ):
                continue
            raise ValueError(f"{catalog} already exists with different bytes; choose a new package version")
        pending.append((payload, catalog))
    # Resolve every no-overwrite conflict before writing any selected package.
    for payload, catalog in pending:
        (repository / payload).parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(staging / payload, repository / payload)
        (repository / catalog).parent.mkdir(parents=True, exist_ok=True)
        with (repository / catalog).open("xb") as target:
            target.write((staging / catalog).read_bytes())
    return len(pending)


def import_catalogs(repository, configuration):
    if configuration["schemaVersion"] != 1:
        raise ValueError("unsupported import configuration version")
    publisher = identifier(configuration["publisher"])
    with tempfile.TemporaryDirectory(prefix="marketplace-import-") as temporary:
        temporary = Path(temporary)
        staging = temporary / "registry"
        staging.mkdir()
        for directory in ("templates", "policy", "revocations"):
            shutil.copytree(repository / directory, staging / directory)
        git_sources = GitSources(temporary / "git")
        packages = []
        for source in configuration["sources"]:
            identifier(source["name"])
            catalog_path = relative_path(source["catalog"])
            checkout = git_sources.checkout(source["repository"], source["commit"], [catalog_path])
            catalog = json.loads((checkout / catalog_path).read_text(encoding="utf-8"))
            if catalog["name"] != source["name"]:
                raise ValueError("catalog name does not match the configured source")
            entries = {}
            for entry in catalog["plugins"]:
                name = identifier(entry["name"])
                if name in entries:
                    raise ValueError(f"duplicate plugin in source catalog: {name}")
                entries[name] = entry
            for spec in source["imports"]:
                entry = entries[spec["plugin"]]
                if entry.get("policy", {}).get("installation", "AVAILABLE") != "AVAILABLE":
                    raise ValueError("selected plugin is not available for installation")
                packages.append(prepare_import(staging, publisher, source, spec, entry, git_sources))
        subprocess.run(
            ["cargo", "run", "--locked", "-p", "marketplace-tool", "--", "validate", str(staging)],
            cwd=repository, check=True,
        )
        count = install_imports(repository, staging, packages)
        print(f"Imported {count} new packages from {len(configuration['sources'])} pinned catalogs. Existing identical packages were retained.")
        print("Use the existing build and verify pipeline to sign and publish the reviewed registry.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path)
    parser.add_argument("--config", type=Path)
    arguments = parser.parse_args()
    repository = arguments.repository.resolve()
    configuration_path = arguments.config or repository / "imports/official-plugin-catalogs.json"
    import_catalogs(repository, json.loads(configuration_path.read_text(encoding="utf-8")))


if __name__ == "__main__":
    main()
