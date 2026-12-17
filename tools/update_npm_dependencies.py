"""Update pinned npm tools in enrolled stdio plugins and CLI skills."""

import argparse
import json
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
VERSION = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")


SCHEMAS = "https://agent-plugins.org/schemas/1.1.0/"
REGISTRY = "io.github.chogng.extensions"


def write_manifest(dest, source, owner, rule, version):
    """Write only the new release, including when the pinned predecessor was archived."""
    mcp_path = dest / "mcp.json"
    config = json.loads(mcp_path.read_bytes()) if mcp_path.exists() else None
    if "id" in source:
        # The enrolled launchers have one CLI or a single standalone stdio server.
        # Do not silently discard other bindings during a dependency bump.
        if any(source.get(k) for k in ("servers", "auth", "connector", "mcp_runtimes", "runtime", "api_url", "url")):
            raise ValueError("review the new plugin settings before updating this launcher")
        listing = {**owner, "packageType": source["type"]}
        for key, field in (("supported_windows", "uiTargets"), ("icon", "icon"),
                           ("capabilities", "capabilities"), ("description", "overview")):
            if key in source:
                listing[field] = source[key]
        manifest = {"name": source["id"], "displayName": source["name"],
                    "extensions": {REGISTRY: listing}}
        for key, field in (("summary", "description"), ("homepage", "homepage"), ("license", "license")):
            if key in source:
                manifest[field] = source[key]
        if "author" in source:
            manifest["author"] = {"name": source["author"]}
        if source.get("permissions"):
            manifest["extensions"]["io.github.chogng.ash"] = {"permissions": source["permissions"]}
        if "server" in rule:
            if config is not None:
                raise ValueError("ambiguous MCP definitions")
            server = {"type": "stdio", "command": source.get("command") or source["mcp_command"],
                      "args": source.get("args", source.get("mcp_args", []))}
            config = {"mcpServers": {rule["server"]: server}}
            if "tools" in source:
                listing["tools"] = source["tools"]
    else:
        manifest = source
        listing = manifest["extensions"][REGISTRY]
        if "displayName" in listing:
            manifest["displayName"] = listing.pop("displayName")
        ash = manifest["extensions"].get("io.github.chogng.ash", {})
        ash.pop("displayName", None)
    ash = manifest["extensions"].get("io.github.chogng.ash", {})
    if config and "permissions" in ash:
        commands = {s.get("command") for s in config["mcpServers"].values() if s.get("type") == "stdio"}
        extra = [p for p in ash["permissions"] if p.get("type") != "process"
                 or "./" + p["executable"] not in commands]
        if extra:
            ash["permissions"] = extra
        else:
            del ash["permissions"]
            if not ash:
                del manifest["extensions"]["io.github.chogng.ash"]
    if isinstance(listing.get("overview"), dict):
        listing["overview"] = listing["overview"]["en"]
    listing.pop("translations", None)
    if "updatedAt" in listing:
        listing["updatedAt"] = datetime.now(timezone.utc).date().isoformat()
    manifest["version"] = version
    for component, data in (("plugin", manifest), ("mcp", config)):
        if data is not None:
            data["$schema"] = f"{SCHEMAS}{component}.schema.json"
            (dest / f"{component}.json").write_text(
                json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )


def semver(value):
    if not VERSION.fullmatch(value):
        raise ValueError(f"Expected stable x.y.z, got {value!r}")
    return tuple(map(int, value.split(".")))


def latest(package):
    url = f"https://registry.npmjs.org/{quote(package, safe='@')}/latest"
    with urlopen(url, timeout=30) as response:
        return json.load(response)


def update(root, identity, rule, metadata, write=False):
    publisher, name = identity.split("/")
    if len({"server", "script", "cli"} & rule.keys()) != 1:
        raise ValueError(f"{identity}: specify exactly one server, CLI or skill script")
    kind = "skill" if "script" in rule else "plugin"
    family = kind + "s"
    base = root / "src" / family / name
    current = max((p for p in base.iterdir() if p.is_dir()), key=lambda p: semver(p.name))
    old, upstream = current.name, metadata["version"]
    package = rule["package"]
    if (metadata["name"] != package or metadata.get("deprecated")
            or metadata.get("license") != rule["license"]
            or metadata.get("engines", {}).get("node") != rule["node"]
            or metadata.get("bin") != rule["bin"]):
        raise ValueError(f"{identity}: upstream metadata changed, review required")
    revoked = json.loads((root / "revocations/revocations.json").read_bytes())["revoked"]
    if any(r["id"] == identity and semver(r["version"]) >= semver(old) for r in revoked):
        raise ValueError(f"{identity}: review revocations before resuming updates")
    manifest = json.loads((current / "plugin.json").read_bytes())
    flat = "id" in manifest
    owner = None
    if flat:
        listing = manifest
        owners = json.loads((root / "policy/plugin-owners.json").read_bytes())
        owner = owners.get(manifest["id"], {})
        declared = (manifest["id"], owner.get("publisher"), manifest["type"])
        source = owner.get("source")
    else:
        listing = manifest["extensions"]["io.github.chogng.extensions"]
        declared = (manifest["name"], listing["publisher"], listing["packageType"])
        source = listing["source"]
    if declared != (name, publisher, kind) or manifest["version"] != old or source != "thirdParty":
        raise ValueError(f"{identity}: expected a matching third-party manifest")
    docs = ["README.md", "THIRD_PARTY_NOTICES.md"]
    if "cli" in rule:
        matches = [c for c in listing["capabilities"]
                   if c["kind"] == "cli" and c["id"] == rule["cli"]]
        if len(matches) != 1 or matches[0]["runtime"] != "node":
            raise ValueError(f"{identity}: expected one Node CLI")
        command = matches[0]["path"]
        if not re.fullmatch(r"cli/[\w.-]+", command):
            raise ValueError(f"{identity}: expected a packaged CLI launcher")
        docs.extend(path.relative_to(current) for path in current.glob("skills/*/SKILL.md"))
    elif "server" in rule:
        if flat:
            servers = manifest.get("servers", {manifest.get("mcp_id", name): manifest})
            server = servers.get(rule["server"], {})
            remote = server.get("urlType") == "mcp" or server.get("mcp_url")
            command = "" if remote else server.get("command", server.get("mcp_command", ""))
        else:
            server = json.loads((current / "mcp.json").read_bytes())["mcpServers"][rule["server"]]
            command = server["command"] if server["type"] == "stdio" else ""
        if not re.fullmatch(r"\./server/[\w.-]+", command):
            raise ValueError(f"{identity}: expected a packaged stdio launcher")
    else:
        command = rule["script"]
        if not re.fullmatch(r"skills/[\w-]+/scripts/[\w.-]+", command):
            raise ValueError(f"{identity}: expected a bundled skill script")
        skill = Path(command).parents[1] / "SKILL.md"
        if not (current / skill).is_file():
            raise ValueError(f"{identity}: missing {skill}")
        docs.append(skill)
    if any(p.is_symlink() for p in [base, current, *current.rglob("*")]):
        raise ValueError(f"{identity}: symbolic links are unsupported")
    launcher = (current / command).read_bytes()
    pins = re.findall(r'"' + re.escape(package) + r'@([^"]+)"', launcher.decode())
    if len(pins) != 1:
        raise ValueError(f"{identity}: expected one exact npm pin")
    pinned = pins[0]
    if rule["versioning"] == "upstream" and pinned == old:
        new = upstream
    elif rule["versioning"] == "patch":
        major, minor, patch = semver(old)
        new = f"{major}.{minor}.{patch + 1}"
    else:
        raise ValueError(f"{identity}: incompatible versioning or misaligned npm pin")
    if semver(upstream) <= semver(pinned):
        print(f"{identity}@{old}: keeping {package}@{pinned} (npm latest {upstream})")
        return False
    target = base / new
    if target.exists() or (root / "catalog" / family / name / f"{new}.json").exists():
        raise FileExistsError(target)
    print(f"{identity}: {old} -> {new}, {package}: {pinned} -> {upstream}")
    if not write:
        return True
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        dest = Path(tmp) / new
        shutil.copytree(current, dest)
        write_manifest(dest, manifest, owner, rule, new)
        pin = f"{package}@{pinned}".encode()
        replacement = f"{package}@{upstream}".encode()
        (dest / command).write_bytes(launcher.replace(b'"' + pin + b'"', b'"' + replacement + b'"'))
        for doc in docs:
            path = dest / doc
            if path.exists():
                content = path.read_bytes().replace(pin, replacement)
                path.write_bytes(content.replace(f"`{pinned}`".encode(), f"`{upstream}`".encode()))
        dest.rename(target)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="create new version directories")
    args = parser.parse_args()
    rules = json.loads((ROOT / "policy/npm-dependencies.json").read_bytes())
    for identity, rule in rules.items():
        update(ROOT, identity, rule, latest(rule["package"]), args.write)


if __name__ == "__main__":
    main()
