#!/usr/bin/env python3
import re
import sys
from pathlib import Path
from urllib.parse import quote, urlencode

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from literature_mcp import Client, PAGE, SEARCH, clean, normalize_doi, offset, page_info, serve, tool

client = Client("api.openalex.org", interval=0.2)
ID = {"type": "string", "maxLength": 250}
FIELDS = "id,doi,title,publication_year,type,authorships,primary_location,cited_by_count,is_retracted"
TOOLS = [
    tool("search_public_works", "Search OpenAlex using the shared public allowance. Prefer the signed-in connector when available.",
         SEARCH, ["query"]),
    tool("get_public_work", "Check a DOI or OpenAlex work ID and list reference IDs using the shared public allowance.",
         {"identifier": ID}, ["identifier"]),
    tool("find_citing_works", "Find works citing this OpenAlex W identifier using the shared public allowance.",
         {"work_id": ID, **PAGE}, ["work_id"]),
]


def work_id(value):
    key = re.sub(r"^https?://openalex\.org/", "", value.strip(), flags=re.I).upper()
    if not re.fullmatch(r"W[0-9]+", key):
        raise ValueError("Expected an OpenAlex work ID such as W2159974629.")
    return key


def citation(item):
    key = work_id(item["id"])
    authors = item.get("authorships") or []
    source = (item.get("primary_location") or {}).get("source") or {}
    result = {"work_id": key, "url": "https://openalex.org/" + key, "title": clean(item.get("title")),
              "doi": normalize_doi(item["doi"]) if item.get("doi") else None,
              "type": clean(item.get("type")), "year": item.get("publication_year"),
              "authors": [clean((a.get("author") or {}).get("display_name"), 100) for a in authors[:8]],
              "authors_truncated": len(authors) > 8, "venue": clean(source.get("display_name")),
              "cited_by_count": item.get("cited_by_count"), "is_retracted": item.get("is_retracted")}
    if "referenced_works" in item:
        refs = item["referenced_works"] or []
        result["references"] = [work_id(ref) for ref in refs[:30]]
        result["references_truncated"] = len(refs) > 30
    return result


def invoke(name, args):
    if name == "get_public_work":
        identifier = args["identifier"].strip()
        if re.match(r"^(?:https?://openalex\.org/)?W", identifier, re.I):
            field, expected = "work_id", work_id(identifier)
            path = expected
        else:
            field, expected = "doi", normalize_doi(identifier)
            path = "https://doi.org/" + quote(expected, safe="/")
        item = client.get("/works/" + path + "?select=" + FIELDS + ",referenced_works")
        row = citation(item)
        if (row[field] or "").casefold() != expected.casefold():
            raise ValueError("OpenAlex returned a different record.")
        return {"source": "OpenAlex", "records": [row]}
    else:
        limit = args.get("limit", 5)
        start = offset(args, maximum=10000 - limit)
        if start % limit:
            raise ValueError("Keep the original limit when paging.")
        params = {"select": FIELDS, "per_page": limit, "page": 1 + start // limit}
        if name == "find_citing_works":
            params["filter"] = "referenced_works:" + work_id(args["work_id"])
        else:
            params["search"] = args["query"]
        result = client.get("/works?" + urlencode(params))
        records = [citation(item) for item in result["results"][:limit]]
        return {"source": "OpenAlex", "records": records,
                **page_info(start, limit, result.get("meta", {}).get("count"), maximum=10000 - limit)}


if __name__ == "__main__":
    serve("openalex-public", TOOLS, invoke, "0.2.1")
