"""Check Linear's OAuth connector and its optional remote MCP binding offline."""

import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[3]
version = sys.argv[1]
package = root / "src/plugins/linear" / version
sys.path.insert(0, str(root / "tests"))
from release import release, server_definition

manifest = release(package)
capabilities = {item["kind"]: item for item in manifest["capabilities"]
                if item["kind"] != "mcp" or item["id"] == "linear"}

connector = capabilities["connector"].get("declaration") or json.loads((package / capabilities["connector"]["path"]).read_bytes())
assert connector["id"] == "linear"
assert connector["authentication"] == "oauth"
assert connector.get("mcpServer") == capabilities.get("mcp", {}).get("id")
if "mcp" in capabilities:
    server = server_definition(package, capabilities["mcp"])
    assert server["transport"] == "http"
    assert server["url"] == "https://mcp.linear.app/mcp"
