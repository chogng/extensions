"""Shared read-only MCP adapter. Each release ships a standalone copy."""

import http.client
import json
import os
import re
import ssl
import sys
import time
from urllib.parse import unquote
from xml.etree import ElementTree

MAX_REQUEST = 32768
MAX_RESPONSE = 2 * 1024 * 1024
VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
QUERY = {"type": "string", "minLength": 1, "maxLength": 300}
LIMIT = {"type": "integer", "minimum": 1, "maximum": 10, "default": 5}
DOI = {"type": "string", "minLength": 1, "maxLength": 250}
CURSOR = {"type": "string", "minLength": 1, "maxLength": 2048,
          "description": "Copy next_cursor from the previous result. Keep the query, filters and limit unchanged."}
PAGE = {"limit": LIMIT, "cursor": CURSOR}
SEARCH = {"query": QUERY, **PAGE}


def clean(value, limit=500):
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def accession(value, pattern, example):
    if not isinstance(value, str) or not re.fullmatch(pattern, value.strip(), re.I | re.ASCII):
        raise ValueError(f"Expected an identifier such as {example}.")
    return value.strip().upper()


def offset(args, maximum=9999):
    value = args.get("cursor", "0")
    if not re.fullmatch(r"[0-9]{1,9}", value) or int(value) > maximum:
        raise ValueError("Invalid cursor. Use next_cursor from the previous result.")
    return int(value)


def page_info(start, limit, total, *, maximum=9999):
    if total is None:
        return {}
    total = int(total)
    result = {"total": total}
    if start + limit < total:
        if start + limit <= maximum:
            result["next_cursor"] = str(start + limit)
        else:
            result["truncated"] = True
    return result


def normalize_doi(value):
    doi = value.strip()
    link = re.match(r"https?://(?:dx\.)?doi\.org/", doi, re.I)
    doi = unquote(doi[link.end():]) if link else re.sub(r"^doi:\s*", "", doi, flags=re.I)
    if (not re.fullmatch(r"10\.\d{4,9}/\S+", doi) or not doi.isprintable()
            or any(part in (".", "..") for part in doi.split("/"))):
        raise ValueError("Expected a DOI such as 10.1234/example.")
    return doi


class Client:
    def __init__(self, host, interval=0, *, use_certifi=False, timeout=15):
        self.host = host
        self.interval = interval
        self.use_certifi = use_certifi
        self.timeout = timeout
        self.ready = 0

    def get(self, path, *, xml=False, with_headers=False, allow_empty=False):
        wait = self.ready - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        options = {"timeout": self.timeout}
        if self.use_certifi:
            # Only the PDB release declares this dependency. Keep system trust and
            # add modern CA roots missing from some managed Python distributions.
            try:
                import certifi
            except ImportError as exc:
                raise ValueError("Install the plugin's locked certifi dependency.") from exc
            context = ssl.create_default_context()
            context.load_verify_locations(cafile=certifi.where())
            options["context"] = context
        proxy = os.environ.get("HTTPS_PROXY")
        if proxy:
            match = re.fullmatch(r"http://(127\.0\.0\.1|10\.0\.2\.2):([1-9][0-9]{0,4})/?", proxy)
            if not match or int(match[2]) > 65535 or (match[1] == "10.0.2.2" and sys.platform != "linux"):
                raise ValueError("Invalid managed HTTPS proxy.")
            connection = http.client.HTTPSConnection(match[1], int(match[2]), **options)
            connection.set_tunnel(self.host, 443)
        else:
            connection = http.client.HTTPSConnection(self.host, **options)
        try:
            self.ready = time.monotonic() + self.interval
            connection.request("GET", path, headers={
                "User-Agent": "AshLiterature/1.0 (https://github.com/chogng/extensions)",
                "Accept": "application/xml, application/atom+xml, text/xml" if xml else "application/json",
            })
            response = connection.getresponse()
            if allow_empty and response.status == 204:
                return None
            if response.status == 404:
                raise ValueError(f"No record found at {self.host}.")
            if response.status == 429:
                if self.host == "api.openalex.org":
                    raise ValueError("OpenAlex public rate limit reached. Try the signed-in connector or retry later.")
                raise ValueError(f"{self.host} rate limit reached. Try again later.")
            if response.status in (400, 422):
                raise ValueError(f"{self.host} rejected the request. Check the query, identifier or cursor.")
            if response.status != 200:
                raise ValueError(f"{self.host} returned HTTP {response.status}.")
            data = response.read(MAX_RESPONSE + 1)
            if len(data) > MAX_RESPONSE:
                raise ValueError("Response too large. Reduce the limit or narrow the query.")
            if xml:
                if b"<!ENTITY" in data or b"\0" in data:
                    raise ValueError("Unexpected XML declaration.")
                return ElementTree.fromstring(data)
            result = json.loads(data)
            if not isinstance(result, (list, dict)):
                raise ValueError(f"Invalid response from {self.host}.")
            return (result, response.headers) if with_headers else result
        except ssl.SSLCertVerificationError as exc:
            raise ValueError(f"Could not verify the HTTPS certificate for {self.host}.") from exc
        except TimeoutError as exc:
            raise ValueError(f"Request to {self.host} timed out. Try again later.") from exc
        except (OSError, http.client.HTTPException) as exc:
            if proxy and str(exc).startswith("Tunnel connection failed: 403"):
                raise ValueError(f"Ash blocked the HTTPS connection to {self.host}. "
                                 "Check plugin permissions and whether DNS returns a public address. "
                                 "No search results were received.") from exc
            raise ValueError(f"Cannot reach {self.host}. Check network access.") from exc
        except (json.JSONDecodeError, UnicodeError, ElementTree.ParseError, LookupError) as exc:
            raise ValueError(f"Invalid response from {self.host}.") from exc
        finally:
            connection.close()


def tool(name, description, fields, required):
    return {
        "name": name, "description": description,
        "inputSchema": {"type": "object", "properties": fields, "required": required,
                        "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": True},
    }


def checked_call(spec, args, invoke):
    schema = spec["inputSchema"]
    if not isinstance(args, dict) or args.keys() - schema["properties"].keys():
        raise ValueError("Check required and allowed arguments.")
    for key in schema["required"]:
        if key not in args:
            raise ValueError(f"Missing required argument {key}.")
    for key, value in args.items():
        field = schema["properties"][key]
        if field["type"] == "integer":
            valid = type(value) is int and field["minimum"] <= value <= field["maximum"]
        elif field["type"] == "boolean":
            valid = type(value) is bool
        else:
            valid = (isinstance(value, str) and value.strip() and value.isprintable()
                     and len(value) <= field["maxLength"]
                     and ("enum" not in field or value in field["enum"]))
        if not valid:
            raise ValueError(f"Invalid {key}.")
    return invoke(spec["name"], args)


def handle(message, server, tools, invoke, version=None):
    reply = {"jsonrpc": "2.0", "id": None}

    def error(code, text):
        return {**reply, "error": {"code": code, "message": text}}

    if (not isinstance(message, dict) or message.get("jsonrpc") != "2.0"
            or not isinstance(message.get("method"), str)):
        return error(-32600, "Invalid request")
    if "id" not in message:
        return None
    if type(message["id"]) not in (str, int):
        return error(-32600, "Invalid request ID")
    reply["id"] = message["id"]
    method, params = message["method"], message.get("params", {})
    if not isinstance(params, dict):
        return error(-32602, "Invalid parameters")
    if method == "initialize":
        requested = params.get("protocolVersion")
        result = {
            "protocolVersion": requested if requested in VERSIONS else VERSIONS[0],
            "serverInfo": {"name": server, "version": version},
            "capabilities": {"tools": {}},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": tools}
    elif method == "tools/call":
        spec = next((t for t in tools if params.get("name") == t["name"]), None)
        if not spec:
            return error(-32602, "Unknown tool")
        try:
            payload = checked_call(spec, params.get("arguments", {}), invoke)
            text = json.dumps(payload, ensure_ascii=False, allow_nan=False)
            result = {"isError": False, "structuredContent": payload}
        except ValueError as exc:
            text = str(exc)
            result = {"isError": True}
        except (KeyError, IndexError, TypeError, AttributeError, ArithmeticError, RecursionError):
            text = f"Unexpected response from {server}."
            result = {"isError": True}
        result["content"] = [{"type": "text", "text": text}]
    else:
        return error(-32601, "Method not found")
    return {**reply, "result": result}


def serve(server, tools, invoke, version):
    stream = sys.stdin.buffer
    while line := stream.readline(MAX_REQUEST + 1):
        try:
            if len(line) > MAX_REQUEST:
                while line and not line.endswith(b"\n"):
                    line = stream.readline(MAX_REQUEST + 1)
                raise ValueError
            response = handle(json.loads(line.decode("utf-8")), server, tools, invoke, version)
        except (ValueError, RecursionError):
            response = {"jsonrpc": "2.0", "id": None,
                        "error": {"code": -32700, "message": "Invalid or oversized request"}}
        if response is not None:
            print(json.dumps(response), flush=True)
