#!/usr/bin/env python3
import re
import sys
from pathlib import Path
from urllib.parse import urlencode

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from literature_mcp import Client, DOI, SEARCH, clean, normalize_doi, serve, tool

client = Client("api.biorxiv.org", interval=1)
index = Client("www.ebi.ac.uk", interval=0.25)
ARCHIVES = {"biorxiv": "bioRxiv", "medrxiv": "medRxiv"}
ARCHIVE = {"type": "string", "enum": list(ARCHIVES), "maxLength": 7,
           "description": "Limit the lookup to one archive. Omit to check both."}
TOOLS = [
    tool("search_preprints", "Search bioRxiv and medRxiv preprints indexed by Europe PMC. "
         "Use get_preprint to verify versions and publication status.",
         {**SEARCH, "archive": ARCHIVE}, ["query"]),
    tool("get_preprint", "Check a preprint DOI in the source archive. Returns the latest or requested "
         "version, its abstract and any linked journal DOI.",
         {"doi": DOI, "archive": ARCHIVE, "version": {"type": "integer", "minimum": 1, "maximum": 999}}, ["doi"]),
]


def preprint_doi(value):
    doi = normalize_doi(value)
    if not re.fullmatch(r"10\.[0-9]{4,9}/[A-Za-z0-9._-]+", doi):
        raise ValueError("Expected a preprint DOI without a version suffix or URL parameters.")
    return doi


def record(doi, archive, title, authors, date):
    return {"doi": doi, "archive": archive, "type": "preprint", "title": clean(title),
            "authors": [clean(a, 100) for a in authors[:8]], "authors_truncated": len(authors) > 8,
            "date": clean(date), "url": "https://doi.org/" + doi}


def search(args, archives):
    publishers = " OR ".join(f'PUBLISHER:"{ARCHIVES[k]}"' for k in archives)
    limit = args.get("limit", 5)
    cursor = args.get("cursor", "*")
    params = {"query": f'SRC:PPR AND ({publishers}) AND ({args["query"]})',
              "resultType": "core", "format": "json", "pageSize": limit, "cursorMark": cursor}
    data = index.get("/europepmc/webservices/rest/search?" + urlencode(params))
    records = []
    for item in data["resultList"]["result"][:limit]:
        archive = item["bookOrReportDetails"]["publisher"].lower()
        if item["source"] != "PPR" or archive not in archives:
            raise ValueError("Europe PMC returned a record from a different archive.")
        authors = [a.get("fullName") for a in (item.get("authorList") or {}).get("author", [])]
        row = record(preprint_doi(item["doi"]), archive, item.get("title"), authors, item.get("firstPublicationDate"))
        row["abstract"] = clean(item.get("abstractText"), 800) or None
        row["abstract_truncated"] = len(clean(item.get("abstractText"), 801)) > 800
        records.append(row)
    result = {"source": "Europe PMC", "total": data["hitCount"], "records": records}
    token = data.get("nextCursorMark")
    if token and token != cursor and len(records) == limit and data["hitCount"] > limit:
        result["next_cursor"] = token
    return result


def invoke(name, args):
    archives = [args["archive"]] if "archive" in args else list(ARCHIVES)
    if name == "search_preprints":
        return search(args, archives)
    doi = preprint_doi(args["doi"])
    for archive in archives:
        data = client.get(f"/details/{archive}/{doi}")
        status = data["messages"][0]["status"]
        if status == "no posts found" and not data.get("collection"):
            continue
        if status != "ok":
            raise ValueError("The preprint archive could not resolve this DOI.")
        versions = {}
        for item in data["collection"]:
            if item["server"].lower() != archive or preprint_doi(item["doi"]).lower() != doi.lower():
                raise ValueError("The archive returned a different DOI or server.")
            versions[int(item["version"])] = item
        if not versions:
            continue
        version = args.get("version", max(versions))
        if version not in versions:
            raise ValueError("No such version. Omit version to check the latest record.")
        item = versions[version]
        authors = [a for a in (item.get("authors") or "").split(";") if a.strip()]
        row = record(doi, archive, item["title"], authors, item.get("date"))
        published = clean(item.get("published"))
        abstract = clean(item.get("abstract"), 3001)
        row.update(version=version, available_versions=sorted(versions), category=clean(item.get("category")),
                   abstract=abstract[:3000] or None, abstract_truncated=len(abstract) > 3000,
                   published_doi=normalize_doi(published) if published.startswith("10.") else None,
                   url=f"https://www.{archive}.org/content/{doi}v{version}")
        return {"source": ARCHIVES[archive], "records": [row]}
    raise ValueError("No preprint found for that DOI in the selected archives.")


if __name__ == "__main__":
    serve("biorxiv", TOOLS, invoke, "0.1.0")
