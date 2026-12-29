#!/usr/bin/env python3
import hashlib
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from urllib.parse import quote, urlencode
from literature_mcp import CURSOR, Client, DOI, SEARCH, clean, normalize_doi, serve, tool

client = Client("api.crossref.org", interval=1)
TOOLS = [
    tool("search_papers", "Search Crossref metadata by public title, author or topic. Results are candidates.",
         SEARCH, ["query"]),
    tool("lookup_doi", "Check a DOI against its Crossref record, including available corrections or retractions.",
         {"doi": DOI}, ["doi"]),
]


def citation(item):
    doi = normalize_doi(item["DOI"])
    names = item.get("author") or []
    authors = []
    for author in names[:8]:
        text = clean(author.get("name")) or " ".join(
            filter(None, [clean(author.get("given")), clean(author.get("family"))]))
        if text:
            authors.append(text[:100])
    parts = (item.get("published") or {}).get("date-parts") or [[]]
    year = next(iter(parts[0] or []), None)
    record = {"doi": doi, "type": clean(item.get("type")), "url": "https://doi.org/" + quote(doi, safe="/"),
              "title": clean((item.get("title") or [""])[0]), "authors": authors,
              "authors_truncated": len(names) > 8, "year": year if type(year) is int else None,
              "venue": clean((item.get("container-title") or [""])[0])}
    for field in ("update-to", "updated-by"):
        if item.get(field):
            record[field] = [{"type": clean(update.get("type")), "doi": clean(update.get("DOI"))}
                             for update in item[field][:10]]
    return record


def search(args):
    # Crossref relevance scores can move between calls. Carry recent DOI
    # fingerprints in the client cursor and send only the service token upstream.
    token, recent = "*", []
    if "cursor" in args:
        history, _, token = args["cursor"].partition(":")
        if not token or not re.fullmatch(r"[a-f0-9]{16}(?:\.[a-f0-9]{16}){0,19}", history):
            raise ValueError("Use the next_cursor returned by Crossref search.")
        recent = history.split(".")
    limit = args.get("limit", 5)
    records = []
    result = {"source": "Crossref", "records": records}
    # Advance at most once past an entirely overlapping page.
    for _ in range(2):
        query = urlencode({"query.bibliographic": args["query"], "rows": limit,
                           "cursor": token, "sort": "score", "order": "desc",
                           "filter": "type:journal-article,type:proceedings-article,type:posted-content",
                           "select": "DOI,title,author,published,container-title,type"})
        message = client.get("/works?" + query)["message"]
        if "total-results" in message:
            result["total"] = message["total-results"]
        items = message["items"][:limit]
        for item in items:
            record = citation(item)
            key = hashlib.sha256(record["doi"].casefold().encode()).hexdigest()[:16]
            if key not in recent:
                recent.append(key)
                records.append(record)
        following = message.get("next-cursor")
        if (len(items) < limit or not following or following == token
                or message.get("total-results", limit + 1) <= limit):
            break
        token = following
        if records:
            cursor = ".".join(recent[-20:]) + ":" + token
            if len(cursor) <= CURSOR["maxLength"]:
                result["next_cursor"] = cursor
            break
    return result


def invoke(name, args):
    if name == "lookup_doi":
        doi = normalize_doi(args["doi"])
        record = citation(client.get("/works/" + quote(doi, safe=""))["message"])
        if record["doi"].casefold() != doi.casefold():
            raise ValueError("Crossref returned a different DOI.")
        return {"source": "Crossref", "records": [record]}
    return search(args)


if __name__ == "__main__":
    serve("crossref", TOOLS, invoke, "0.2.0")
