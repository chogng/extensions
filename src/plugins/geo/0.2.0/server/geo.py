#!/usr/bin/env python3
import re
import sys
from pathlib import Path
from urllib.parse import urlencode

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from literature_mcp import identifiers
from literature_mcp import Client, SEARCH, accession, clean, offset, page_info, serve, tool

# Share the keyless three-requests-per-second budget with PubMed.
# Leave room for the independently installed PubMed plugin on the same IP.
client = Client("eutils.ncbi.nlm.nih.gov", interval=1)
TOOLS = [
    tool("search_datasets", "Search NCBI Gene Expression Omnibus (GEO) for public GSE data series. "
         "Use keywords or Entrez GEO DataSets field tags.", SEARCH, ["query"]),
    tool("get_dataset", "Check one to ten comma-separated NCBI GEO series (GSE) accessions for summaries, platforms, sample counts "
         "and linked PubMed IDs.", {"accession": {"type": "string", "maxLength": 150}}, ["accession"]),
]


def endpoint(action, **params):
    fields = {"db": "gds", "retmode": "json", "tool": "ash_literature", **params}
    return f"/entrez/eutils/{action}.fcgi?" + urlencode(fields)


def series(value):
    return accession(value, r"GSE[1-9][0-9]{0,10}", "GSE100")


def record(item, expected):
    key = series(item["accession"])
    if item.get("entrytype") != "GSE" or (expected and key != expected):
        raise ValueError("GEO returned a different data series.")
    count = item.get("n_samples")
    limit = 2000 if expected else 500
    summary = clean(item.get("summary"), limit + 1)
    platforms = re.findall(r"[0-9]+", item.get("gpl") or "")
    return {"accession": key, "title": clean(item.get("title")),
            "url": "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=" + key,
            "summary": summary[:limit], "summary_truncated": len(summary) > limit,
            "organism": clean(item.get("taxon")), "study_type": clean(item.get("gdstype")),
            "sample_count": int(count) if str(count).isdigit() else None,
            "platforms": ["GPL" + p for p in platforms[:20]],
            "published": clean(item.get("pdat")).replace("/", "-"),
            "bioproject": clean(item.get("bioproject")) or None,
            "pmids": [str(p) for p in item.get("pubmedids") or [] if re.fullmatch(r"[1-9][0-9]{0,9}", str(p))][:20]}


def invoke(name, args):
    keys = identifiers(args["accession"], series) if name == "get_dataset" else []
    expected = keys[0] if len(keys) == 1 else None
    term = " OR ".join(k + "[ACCN]" for k in keys) if keys else args["query"]
    limit = len(keys) or args.get("limit", 5)
    start = offset(args)
    data = client.get(endpoint("esearch", term=f"({term}) AND gse[ETYP]", retmax=limit, retstart=start))
    result = data["esearchresult"]
    if result.get("errorlist") or result.get("ERROR"):
        raise ValueError("GEO could not interpret the search. Check the terms and field tags.")
    ids = result["idlist"][:limit]
    if any(not re.fullmatch(r"[1-9][0-9]{0,12}", key) for key in ids):
        raise ValueError("GEO returned an invalid record ID.")
    records = []
    if ids:
        items = client.get(endpoint("esummary", id=",".join(ids)))["result"]
        for uid in ids:
            if uid not in items or items[uid].get("uid") != uid or items[uid].get("error"):
                raise ValueError("GEO could not retrieve the requested series. Try a smaller limit.")
            records.append(record(items[uid], expected))
    if expected and not records:
        raise ValueError("No GEO series found for that accession.")
    if len(keys) > 1:
        found = {row["accession"]: row for row in records}
        if found.keys() - set(keys):
            raise ValueError("GEO returned a different series.")
        return {"source": "NCBI GEO", "records": [found[k] for k in keys if k in found],
                "missing_ids": [k for k in keys if k not in found]}
    page = {} if expected else page_info(start, limit, result["count"])
    return {"source": "NCBI GEO", "records": records, **page}


if __name__ == "__main__":
    serve("geo", TOOLS, invoke, "0.2.0")
