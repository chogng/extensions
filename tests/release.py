"""Read package declarations for plugin integration tests, including archived versions."""

import json
from pathlib import Path


def sources(manifest):
    if "servers" in manifest:
        return {key: entry for key, entry in manifest["servers"].items()
                if entry.get("urlType") != "api" or "command" in entry}
    if "mcp_command" in manifest or manifest.get("mcp_url") or "command" in manifest or manifest.get("urlType") == "mcp":
        return {manifest.get("mcp_id", manifest["id"]): manifest}
    return {}


def mcp_servers(package, manifest):
    servers = {}
    for name, server in sources(manifest).items():
        endpoint = server["url"] if server.get("urlType") == "mcp" else server.get("mcp_url")
        if endpoint:
            servers[name] = {"type": "streamable-http", "url": endpoint}
        else:
            servers[name] = {"type": "stdio", "command": server.get("command") or server["mcp_command"],
                             "args": server.get("args", server.get("mcp_args", []))}
    if servers:
        return servers
    path = package / "mcp.json"
    return json.loads(path.read_bytes())["mcpServers"] if path.exists() else {}


def release(package):
    plugin = package / "plugin.json"
    if not plugin.exists():
        archive = package.parents[3] / "catalog/plugins" / package.parent.name / f"{package.name}.json"
        return json.loads(archive.read_bytes())
    manifest = json.loads(plugin.read_bytes())
    if "id" in manifest:
        owners = json.loads((package.parents[3] / "policy/plugin-owners.json").read_bytes())
        listing = {**manifest, **owners[manifest["id"]], "displayName": manifest["name"],
                   "packageType": manifest["type"], "uiTargets": manifest["supported_windows"]}
        name, author = manifest["id"], manifest["author"]
    else:
        listing = manifest.get("extensions", {}).get("io.github.chogng.extensions")
        if listing is None:
            ash = manifest.get("extensions", {}).get("io.github.chogng.ash", {})
            owners = json.loads((package.parents[3] / "policy/plugin-owners.json").read_bytes())
            listing = {**ash, **owners[manifest["name"]], "packageType": "plugin", "uiTargets": ash.get("supported_windows")}
        name, author = manifest["name"], manifest.get("author", {}).get("name")
    listing["displayName"] = manifest.get("displayName", listing.get("displayName", name))
    capabilities = list(listing.get("capabilities", []))
    for server_id, server in listing.get("servers", sources(manifest)).items():
        if server.get("auth") or "connector" in server:
            config = server.get("connector", {})
            key = config.get("id", server_id)
            declaration = {"schemaVersion": 1, "id": key, "mcpServer": server_id,
                           "displayName": config.get("name", server.get("name", manifest["name"])),
                           "authentication": server.get("auth") or "none"}
            capabilities.append({"kind": "connector", "id": key, "declaration": declaration})
    for skill in sorted(package.glob("skills/*/SKILL.md")):
        capabilities.append({"kind": "skill", "id": skill.parent.name, "path": f"skills/{skill.parent.name}"})
    for server_id in mcp_servers(package, manifest):
        capabilities.append({"kind": "mcp", "id": server_id, "path": "mcp.json"})
    return {
        **listing, "id": f"{listing['publisher']}/{name}",
        "version": manifest["version"], "developer": author,
        "capabilities": capabilities,
    }


def server_definition(package: Path, entry):
    if entry["path"] != "mcp.json":
        return json.loads((package / entry["path"]).read_bytes())
    manifest = json.loads((package / "plugin.json").read_bytes())
    server = mcp_servers(package, manifest)[entry["id"]]
    return {**server, "args": server.get("args", []),
            "transport": "http" if server["type"] == "streamable-http" else server["type"]}
