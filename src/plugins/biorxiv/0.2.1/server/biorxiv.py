#!/usr/bin/env python3
import hashlib
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlencode

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from literature_mcp import CURSOR, Catalog, PAGE, choice, string, records, pick, page, require, offset, page_info
from literature_mcp import Client, DOI, SEARCH, ServiceUnavailable, clean, normalize_doi, serve, tool

client = Client("api.biorxiv.org", interval=1, timeout=35)
index = Client("www.ebi.ac.uk", interval=0.25, timeout=35)
ARCHIVES = {"biorxiv": "bioRxiv", "medrxiv": "medRxiv"}
ARCHIVE = {"type": "string", "enum": list(ARCHIVES), "maxLength": 7,
           "description": "Limit the lookup to one archive. Omit to check both."}
TOOLS = [
    tool("search_preprints", "Search bioRxiv and medRxiv by keyword. Auto uses Europe PMC, with OpenAlex as a fallback after server errors. "
         "Europe PMC pages filter recent duplicate DOIs. Continue with next_cursor even on a short page. Use get_preprint to verify versions and publication status.",
         {**SEARCH, "archive": ARCHIVE, "index": choice("auto", "openalex", "europe_pmc")}, ["query"]),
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
            "date": clean(date), "url": "https://doi.org/" + doi if doi else None}


SOURCE_IDS = {"biorxiv": "S4306402567", "medrxiv": "S3005729997"}


def openalex_search(args, archives):
    allowed = {SOURCE_IDS[name]: name for name in archives}
    cursor = args.get("cursor", "oa:*").removeprefix("oa:")
    require(re.fullmatch(r"\*|[a-zA-Z0-9_.+/=-]{1,2000}", cursor), "Invalid OpenAlex page cursor.")
    limit = args.get("limit", 5)
    data = openalex.get("/works", params={
        "filter": "primary_location.source.id:" + "|".join(allowed),
        "search": args["query"], "cursor": cursor, "per_page": limit,
        "select": "id,doi,title,authorships,publication_date,primary_location"})
    rows = []
    for paper in data["results"][:limit]:
        source = paper["primary_location"]["source"]["id"].split("/")[-1]
        require(source in allowed, "OpenAlex returned a different archive.")
        authors = [(a.get("author") or {}).get("display_name") for a in paper.get("authorships") or []]
        doi = preprint_doi(paper["doi"]) if paper.get("doi") else None
        row = record(doi, allowed[source], paper.get("title"), authors, paper.get("publication_date"))
        row["openalex_id"] = paper["id"]
        rows.append(row)
    meta = data["meta"]
    token = meta.get("next_cursor")
    result = records("OpenAlex", rows, total=meta["count"])
    if token and token != cursor and len(rows) == limit and meta["count"] > limit:
        result["next_cursor"] = "oa:" + token
    return result


def search(args, archives):
    provider = args.get("index", "auto")
    cursor = args.get("cursor")
    if cursor:
        selected = "openalex" if cursor.startswith("oa:") else "europe_pmc"
        require(provider in ("auto", selected), "Keep the same index when paging.")
        provider = selected
    if provider == "openalex":
        return openalex_search(args, archives)
    try:
        return europe_search(args, archives)
    except ServiceUnavailable:
        if provider != "auto":
            raise
        result = openalex_search(args, archives)
        result["note"] = "Europe PMC is unavailable. OpenAlex coverage and query syntax differ."
        return result


def europe_page(args, archives, cursor):
    publishers = " OR ".join(f'PUBLISHER:"{ARCHIVES[k]}"' for k in archives)
    limit = args.get("limit", 5)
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
    return records, data["hitCount"], data.get("nextCursorMark")


def europe_search(args, archives):
    # Europe PMC can move a result across the cursor when relevance scores change.
    # Keep the last two maximum-size pages of DOI fingerprints on the client only.
    cursor = args.get("cursor", "*")
    recent = []
    if cursor.startswith("ep:"):
        history, _, cursor = cursor[3:].partition(":")
        require(re.fullmatch(r"[a-f0-9]{16}(?:\.[a-f0-9]{16}){0,19}", history),
                "Use the next_cursor from Europe PMC.")
        recent = history.split(".")
    require(re.fullmatch(r"\*|[A-Za-z0-9_.+/=-]+", cursor), "Invalid Europe PMC cursor.")
    limit = args.get("limit", 5)
    seen_tokens = {cursor}
    result = {"source": "Europe PMC", "records": []}
    # A one-record page can be entirely repeated. Advance once in that case.
    for _ in range(2):
        rows, total, following = europe_page(args, archives, cursor)
        result["total"] = total
        for row in rows:
            key = hashlib.sha256(row["doi"].casefold().encode()).hexdigest()[:16]
            if key not in recent:
                result["records"].append(row)
                recent.append(key)
        if len(rows) < limit or total <= limit or not following or following in seen_tokens:
            return result
        cursor = following
        seen_tokens.add(cursor)
        if result["records"]:
            break
    token = "ep:" + ".".join(recent[-20:]) + ":" + cursor
    require(len(token) <= CURSOR["maxLength"], "Europe PMC returned an oversized page cursor.")
    result["next_cursor"] = token
    return result


def base_invoke(name, args):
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


api = Catalog()

med = Client("api.medrxiv.org", interval=1, timeout=32)
openalex = Client("api.openalex.org", interval=1, timeout=22)
DATE = string("Date in YYYY-MM-DD format.", 10)


@api.register({"archive": ARCHIVE, "view": choice("published", "funder", "posted"), "start": DATE, "end": DATE,
               "funder": string("Nine-character ROR identifier without a URL, required for funder.", 9),
               "category": string("Archive subject from list_categories. Available for posted and funder.", 110),
               **PAGE}, ["archive", "view", "start", "end"])
def browse_preprints(args):
    """Find journal publications, posted preprints or funding acknowledgments in a date range up to 92 days. Dates refer to publication for published and posting for the other views."""
    from datetime import date
    view, archive = args["view"], args["archive"]
    start, end = date.fromisoformat(args["start"]), date.fromisoformat(args["end"])
    require(0 <= (end - start).days < 92, "Select up to 92 consecutive days.")
    kind = {"published": "pubs", "funder": "funder", "posted": "details"}[view]
    prefix = f"/{kind}/{archive}/{start}/{end}"
    if view == "funder":
        funder = args.get("funder", "").lower()
        require(re.fullmatch(r"0[a-z0-9]{6}[0-9]{2}", funder), "Supply a ROR ID such as 00k4n6c32.")
        prefix += "/" + funder
    else:
        require("funder" not in args, "Use the funder view with funder.")
    params = {}
    if "category" in args:
        require(view != "published", "Use a posted or funder search to filter categories.")
        params["category"] = args["category"].lower()
    pos, size = offset(args, maximum=999999), args.get("limit", 5)
    response = client.get(f"{prefix}/{pos}/json", params=params)
    info = response["messages"][0]
    if info["status"] == "no posts found":
        return records(ARCHIVES[archive], [], total=0)
    require(info["status"] == "ok", "The archive rejected this interval or filter.")
    rows = []
    for item in response["collection"][:size]:
        tag = "preprint_" if view == "published" else ""
        # Both archives currently send preprint_doi. The API reference also lists biorxiv_doi.
        raw_doi = (item.get("preprint_doi") or item["biorxiv_doi"]) if view == "published" else item["doi"]
        doi = preprint_doi(raw_doi)
        authors = [v for v in item.get(tag+"authors", "").split(";") if v.strip()]
        row = record(doi, archive, item.get(tag+"title"), authors, item.get(tag+"date"))
        published = item.get("published_doi") or item.get("published") or ""
        row.update(category=clean(item.get(tag+"category")), **pick(item,"version published_journal published_date"))
        if published.startswith("10."):
            row["published_doi"] = normalize_doi(published)
        rows.append(row)
    return records(ARCHIVES[archive], rows, **pick(info, "interval funder"),
                   **page_info(pos, size, info.get("total"), maximum=999999))


@api.register({"archive": ARCHIVE}, ["archive"])
def list_categories(args):
    """List archive category names and collection links from the bundled public subject directory."""
    server = args["archive"]
    categories = json.loads(Path(__file__).with_name("categories.json").read_text(encoding="utf-8"))
    return records(ARCHIVES[server] + " subject directory", [
        {"category": label, "url": f"https://www.{server}.org/collection/{slug}"}
        for slug, label in categories[server].items()], directory_snapshot=True)


@api.register({"archive": ARCHIVE, "series": choice("content", "usage"), "interval": choice("month", "year"),
               **PAGE}, ["archive", "series"])
def archive_statistics(args):
    """List monthly or annual posting, revision, abstract view, full text view or PDF download counts, newest first."""
    server = args["archive"]
    interval = args.get("interval", "month")[0]
    if args["series"] == "usage":
        data = client.get(f"/usage/{interval}/{server}")
    else:
        source = med if server == "medrxiv" else client
        data = source.get(f"/sum/{interval}")
    require(data["messages"]["status"] == "ok", "Archive statistics are unavailable.")
    stats = data[ARCHIVES[server] + " content statistics"]
    return page(ARCHIVES[server], list(reversed(stats)), args)



base_tools = frozenset(spec["name"] for spec in TOOLS)
TOOLS.extend(api.tools)


def invoke(name, args):
    if name in base_tools:
        return base_invoke(name, args)
    return api.invoke(name, args)


if __name__ == "__main__":
    serve("biorxiv", TOOLS, invoke, "0.2.1")
