"""Check the GitHub connector and MCP pairing without network access."""

import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[3]
version = sys.argv[1]
package = root / "src/plugins/github" / version
sys.path.insert(0, str(root / "tests"))
from release import release, server_definition

manifest = release(package)
capabilities = {item["kind"]: item for item in manifest["capabilities"]
                if item["kind"] != "mcp" or item["id"] == "github"}

assert manifest["uiTargets"] == ["ide", "agents"]
assert {"connector", "mcp", "skill"} <= capabilities.keys()
connector = capabilities["connector"].get("declaration") or json.loads((package / capabilities["connector"]["path"]).read_bytes())
server = server_definition(package, capabilities["mcp"])
assert connector["mcpServer"] == capabilities["mcp"]["id"] == "github"
assert server["transport"] == "http"
assert server["url"] == "https://api.githubcopilot.com/mcp/"
