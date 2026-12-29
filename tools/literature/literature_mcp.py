"""Shared read-only MCP adapter. Each release ships a standalone copy."""

import gzip
import http.client
import io
import json
import os
import re
import ssl
import sys
import time
import zlib
from urllib.parse import unquote, urlencode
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


class NotFound(ValueError):
    """The requested resource did not exist."""


class ServiceUnavailable(ValueError):
    """The service returned a temporary server error."""


class TransportError(ValueError):
    """A transient connection failure before any usable results were returned."""


class Client:
    def __init__(self, host, interval=0, *, use_certifi=False, timeout=15, max_bytes=MAX_RESPONSE):
        self.max_bytes = max_bytes
        self.host = host
        self.interval = interval
        self.use_certifi = use_certifi
        self.timeout = timeout
        self.ready = 0

    def get(self, path, **options):
        # Retry a single dropped read, never a submitted form, a rate limit or a denied connection.
        try:
            return self._request(path, **options)
        except TransportError:
            if options.get("body") is not None or options.get("form") is not None:
                raise
            time.sleep(0.6)
            return self._request(path, **options)

    def _request(self, path, *, xml=False, text=False, with_headers=False, allow_empty=False,
            accept=None, params=None, body=None, form=None):
        """Send a read-only database request. Only fixed query endpoints use a POST body."""
        if not path.startswith("/") or path.startswith("//") or "#" in path:
            raise ValueError("Invalid API path.")
        if params:
            path += ("&" if "?" in path else "?") + urlencode(
                {k: v for k, v in params.items() if v is not None}, doseq=True)
        headers = {
            "User-Agent": "AshResearch/1.0 (https://github.com/chogng/extensions)",
            "Accept": accept or ("application/xml, application/atom+xml, text/xml" if xml else
                                 "text/plain, */*" if text else "application/json"),
            "Accept-Encoding": "gzip",
        }
        payload = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            payload = json.dumps(body, allow_nan=False).encode()
        elif form is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            payload = urlencode(form, doseq=True).encode()
        wait = self.ready - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        options = {"timeout": self.timeout}
        if self.use_certifi:
            # Keep system trust and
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
            if payload is None:
                connection.request("GET", path, headers=headers)
            else:
                connection.request("POST", path, body=payload, headers=headers)
            response = connection.getresponse()
            if allow_empty and response.status == 204:
                return None
            if response.status == 404:
                raise NotFound(f"No record found at {self.host}.")
            if response.status == 429:
                if self.host == "api.openalex.org":
                    raise ValueError("OpenAlex public rate limit reached. Try the signed-in connector or retry later.")
                raise ValueError(f"{self.host} rate limit reached. Try again later.")
            if response.status in (400, 422):
                raise ValueError(f"{self.host} rejected the request. Check the query, identifier or cursor.")
            if response.status in (500, 502, 503, 504):
                raise ServiceUnavailable(f"{self.host} returned HTTP {response.status}.")
            if response.status != 200:
                raise ValueError(f"{self.host} returned HTTP {response.status}.")
            data = response.read(self.max_bytes + 1)
            # Some UniProt responses are gzipped twice. Bound both expansion steps.
            for _ in range(2):
                if len(data) > self.max_bytes or not data.startswith(b"\x1f\x8b"):
                    break
                with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
                    data = stream.read(self.max_bytes + 1)
            if len(data) > self.max_bytes:
                raise ValueError("Response too large. Reduce the limit or narrow the query.")
            if text:
                value = data.decode("utf-8-sig")
                if re.match(r"\s*(?:<!doctype\s+html|<html)", value, re.I):
                    raise ValueError(f"{self.host} returned a web page instead of data.")
                return (value, response.headers) if with_headers else value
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
        except (ssl.SSLEOFError, ConnectionResetError, http.client.IncompleteRead,
                http.client.RemoteDisconnected) as exc:
            raise TransportError(f"Connection to {self.host} closed unexpectedly.") from exc
        except (OSError, EOFError, zlib.error, http.client.HTTPException) as exc:
            if proxy and str(exc).startswith("Tunnel connection failed: 403"):
                raise ValueError(f"Ash blocked the HTTPS connection to {self.host}. "
                                 "Check plugin permissions and the system proxy route. "
                                 "No search results were received.") from exc
            raise ValueError(f"Cannot reach {self.host}. Check network access.") from exc
        except (json.JSONDecodeError, UnicodeError, ElementTree.ParseError, LookupError) as exc:
            raise ValueError(f"Invalid response from {self.host}.") from exc
        finally:
            connection.close()

    def graphql(self, path, query, **variables):
        """Only adapter-owned, named read queries are accepted. Values are variables."""
        if not query.lstrip().startswith("query "):
            raise ValueError("Expected a read query.")
        data = self.get(path, body={"query": query, "variables": variables})
        if data.get("errors") or not isinstance(data.get("data"), dict):
            raise ValueError(f"{self.host} could not complete the query. Check the identifier and filters.")
        return data["data"]


def string(description, size=128):
    return {"type": "string", "minLength": 1, "maxLength": size, "description": description}


def choice(*values, description=None):
    return {"type": "string", "enum": list(values), "maxLength": max(map(len, values)),
            **({"description": description} if description else {})}


def integer(low, high, description):
    return {"type": "integer", "minimum": low, "maximum": high, "description": description}


def require(value, message):
    if not value:
        raise ValueError(message)
    return value


def pick(item, fields):
    """Project a space-separated list of response keys. Never return the entire API object."""
    return {key: item[key] for key in fields.split() if item.get(key) is not None}


def records(source, items, **extra):
    return {"source": source, "records": list(items), **extra}


def page(source, items, args, **extra):
    """Page an already bounded local result set."""
    start, count = offset(args, maximum=999999), args.get("limit", 5)
    return records(source, items[start:start + count], **page_info(start, count, len(items), maximum=999999), **extra)


def page_number(args, first=0):
    start, count = offset(args, maximum=99999), args.get("limit", 5)
    require(start % count == 0, "Keep the same limit when paging.")
    return first + start // count, count


def identifiers(value, validate, maximum=10):
    parts = [part.strip() for part in value.split(",")]
    require(len(parts) <= maximum and all(parts), f"Provide between 1 and {maximum} comma-separated identifiers.")
    return list(dict.fromkeys(validate(part) for part in parts))


def tool(name, description, fields, required):
    return {
        "name": name, "description": description,
        "inputSchema": {"type": "object", "properties": fields, "required": required,
                        "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": True},
    }


class Catalog:
    """Keep the MCP schema and its only allowed handler together."""

    def __init__(self):
        self.tools = []
        self._handlers = {}

    def register(self, fields, required=()):
        def add(fn):
            name = fn.__name__
            if name in self._handlers or not set(required) <= fields.keys():
                raise ValueError(f"Invalid tool declaration for {name}.")
            self.tools.append(tool(name, clean(fn.__doc__), fields, list(required)))
            self._handlers[name] = fn
            return fn
        return add

    def invoke(self, name, args):
        return self._handlers[name](args)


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
            if len(text.encode("utf-8")) > 100000:
                raise ValueError("Result too large. Reduce the limit or select fewer fields.")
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
