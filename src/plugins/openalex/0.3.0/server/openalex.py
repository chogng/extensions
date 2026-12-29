#!/usr/bin/env python3
import re
import sys
from pathlib import Path
from urllib.parse import quote, urlencode

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from literature_mcp import Catalog, choice, records, pick, page_number, require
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


def base_invoke(name, args):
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


api = Catalog()

@api.register({"work_id": ID, **PAGE}, ["work_id"])
def find_references(args):
    """Read the works cited by an OpenAlex work, with titles and DOIs. For papers citing it use find_citing_works."""
    start, size = offset(args), args.get("limit", 5)
    data = client.get("/works", params={"filter": "cited_by:" + work_id(args["work_id"]),
                      "select": FIELDS, "per_page": size, "page": page_number(args, 1)[0]})
    return records("OpenAlex", [citation(item) for item in data["results"][:size]],
                   **page_info(start, size, data["meta"]["count"], maximum=10000-size))


@api.register({"entity": choice("author", "venue"), **SEARCH}, ["entity", "query"])
def find_profiles(args):
    """Search OpenAlex authors or journals and other publication venues by name. Use an A or S identifier for an exact profile."""
    author = args["entity"] == "author"
    kind, prefix = ("authors", "A") if author else ("sources", "S")
    q = re.sub(r"^https?://openalex\.org/", "", args["query"].strip(), flags=re.I)
    fields = "id,display_name,works_count,cited_by_count," + (
        "orcid,last_known_institutions" if author else "type,issn_l,issn,is_oa,host_organization_name")
    exact = re.fullmatch(prefix + r"[0-9]+", q, re.I)
    if exact:
        require("cursor" not in args, "Remove cursor for an exact profile lookup.")
        data = client.get(f"/{kind}/{q.upper()}", params={"select": fields})
        require(data["id"].split("/")[-1] == q.upper(), "OpenAlex returned a different profile.")
        rows, info = [data], {}
    else:
        number, size = page_number(args, 1)
        data = client.get("/" + kind, params={"search": q, "page": number, "per_page": size, "select": fields})
        rows = data["results"][:size]
        info = page_info(offset(args), size, data["meta"]["count"], maximum=10000-size)
    result = []
    for row in rows:
        if author:
            row["last_known_institutions"] = [pick(v, "id display_name country_code")
                                             for v in (row.get("last_known_institutions") or [])[:6]]
        result.append(pick(row, fields.replace(",", " ")))
    return records("OpenAlex", result, **info)



base_tools = frozenset(spec["name"] for spec in TOOLS)
TOOLS.extend(api.tools)


def invoke(name, args):
    if name in base_tools:
        return base_invoke(name, args)
    return api.invoke(name, args)


if __name__ == "__main__":
    serve("openalex-public", TOOLS, invoke, "0.3.0")
