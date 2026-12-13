"""Check Linear's OAuth connector and its optional remote MCP binding offline."""

import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[3]
version = sys.argv[1]
manifest = json.loads((root / f"catalog/plugins/linear/{version}.json").read_bytes())
package = root / "src/plugins/linear" / version
capabilities = {item["kind"]: item for item in manifest["capabilities"]
                if item["kind"] != "mcp" or item["id"] == "linear"}

connector = json.loads((package / capabilities["connector"]["path"]).read_bytes())
assert connector["id"] == "linear"
assert connector["authentication"] == "oauth"
assert connector.get("mcpServer") == capabilities.get("mcp", {}).get("id")
if "mcp" in capabilities:
    server = json.loads((package / capabilities["mcp"]["path"]).read_bytes())
    assert server["transport"] == "http"
    assert server["url"] == "https://mcp.linear.app/mcp"
