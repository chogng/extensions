"""Read package declarations for plugin integration tests, including archived versions."""

import json
from pathlib import Path


def release(package):
    plugin = package / "plugin.json"
    if not plugin.exists():
        archive = package.parents[3] / "catalog/plugins" / package.parent.name / f"{package.name}.json"
        return json.loads(archive.read_bytes())
    manifest = json.loads(plugin.read_bytes())
    listing = manifest["extensions"]["io.github.chogng.extensions"]
    capabilities = list(listing.get("capabilities", []))
    for skill in sorted(package.glob("skills/*/SKILL.md")):
        capabilities.append({"kind": "skill", "id": skill.parent.name, "path": f"skills/{skill.parent.name}"})
    if (package / "mcp.json").exists():
        for name in json.loads((package / "mcp.json").read_bytes())["mcpServers"]:
            capabilities.append({"kind": "mcp", "id": name, "path": "mcp.json"})
    return {
        **listing, "id": f"{listing['publisher']}/{manifest['name']}",
        "version": manifest["version"], "developer": manifest.get("author", {}).get("name"),
        "capabilities": capabilities,
    }


def server_definition(package: Path, entry):
    definition = json.loads((package / entry["path"]).read_bytes())
    if entry["path"] != "mcp.json":
        return definition
    server = definition["mcpServers"][entry["id"]]
    return {**server, "args": server.get("args", []),
            "transport": "http" if server["type"] == "streamable-http" else server["type"]}
