#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from urllib.parse import quote, urlencode
from literature_mcp import Client, DOI, LIMIT, QUERY, clean, normalize_doi, serve, tool

client = Client("api.crossref.org", interval=1)
TOOLS = [
    tool("search_papers", "Search Crossref metadata by public title, author or topic. Results are candidates.",
         {"query": QUERY, "limit": LIMIT}, ["query"]),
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


def invoke(name, args):
    if name == "lookup_doi":
        doi = normalize_doi(args["doi"])
        record = citation(client.get("/works/" + quote(doi, safe=""))["message"])
        if record["doi"].casefold() != doi.casefold():
            raise ValueError("Crossref returned a different DOI.")
        records = [record]
    else:
        limit = args.get("limit", 5)
        query = urlencode({"query.bibliographic": args["query"], "rows": limit,
                           "filter": "type:journal-article,type:proceedings-article,type:posted-content",
                           "select": "DOI,title,author,published,container-title,type"})
        items = client.get("/works?" + query)["message"]["items"]
        records = [citation(item) for item in items[:limit]]
    return {"source": "Crossref", "records": records}


if __name__ == "__main__":
    serve("crossref", TOOLS, invoke)
