"""Check the GitHub connector and MCP pairing without network access."""

import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[3]
version = sys.argv[1]
manifest = json.loads((root / f"catalog/plugins/github/{version}.json").read_bytes())
package = root / "src/plugins/github" / version
capabilities = {item["kind"]: item for item in manifest["capabilities"]
                if item["kind"] != "mcp" or item["id"] == "github"}

assert manifest["uiTargets"] == ["ide", "agents"]
assert {"connector", "mcp", "skill"} <= capabilities.keys()
connector = json.loads((package / capabilities["connector"]["path"]).read_bytes())
server = json.loads((package / capabilities["mcp"]["path"]).read_bytes())
assert connector["mcpServer"] == capabilities["mcp"]["id"] == "github"
assert server["transport"] == "http"
assert server["url"] == "https://api.githubcopilot.com/mcp/"
