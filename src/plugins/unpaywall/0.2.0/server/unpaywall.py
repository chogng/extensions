#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import re
from urllib.parse import quote, urlencode, urlsplit
from literature_mcp import Client, DOI, clean, normalize_doi, serve, tool

client = Client("api.unpaywall.org")
TOOLS = [
    tool("find_open_access", "Send a DOI and an explicitly approved contact email to Unpaywall. "
         "Return open locations and licenses without downloading files. Never infer the email.",
         {"doi": DOI, "email": {"type": "string", "maxLength": 254,
          "description": "Contact email the user supplied for Unpaywall. Visible in the tool request."}},
         ["doi", "email"]),
]


def link(value):
    if isinstance(value, str) and value.isprintable() and len(value) <= 2048:
        try:
            parsed = urlsplit(value)
            if parsed.scheme in ("http", "https") and parsed.hostname and parsed.username is None:
                return value
        except ValueError:
            pass
    return None


def invoke(name, args):
    doi = normalize_doi(args["doi"])
    email = args["email"].strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+", email):
        raise ValueError("A contact email supplied for Unpaywall is required.")
    data = client.get("/v2/" + quote(doi, safe="/") + "?" + urlencode({"email": email}))
    if normalize_doi(data["doi"]).casefold() != doi.casefold() or type(data["is_oa"]) is not bool:
        raise ValueError("Unpaywall returned an inconsistent record.")
    locations = []
    seen = set()
    for loc in [data.get("best_oa_location"), *(data.get("oa_locations") or [])]:
        if not loc:
            continue
        pdf = link(loc.get("url_for_pdf"))
        url = link(loc.get("url_for_landing_page")) or link(loc.get("url")) or pdf
        if not url or (url, pdf) in seen:
            continue
        seen.add((url, pdf))
        locations.append({"url": url, "pdf_url": pdf, "host_type": clean(loc.get("host_type")),
                          "version": clean(loc.get("version")), "license": clean(loc.get("license")) or None})
        if len(locations) == 10:
            break
    return {"source": "Unpaywall", "doi": doi, "title": clean(data.get("title")),
            "is_oa": data["is_oa"], "oa_status": clean(data.get("oa_status")), "locations": locations}


if __name__ == "__main__":
    serve("unpaywall", TOOLS, invoke, "0.2.0")
