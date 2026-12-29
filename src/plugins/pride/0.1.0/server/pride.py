#!/usr/bin/env python3
import re
import sys
from pathlib import Path
from urllib.parse import urlencode

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from literature_mcp import Client, SEARCH, accession, clean, offset, page_info, serve, tool

client = Client("www.ebi.ac.uk", interval=0.3)
BASE = "/pride/ws/archive/v3/"
TOOLS = [
    tool("search_datasets", "Search the PRIDE Archive for public proteomics datasets by keyword.",
         SEARCH, ["query"]),
    tool("get_dataset", "Look up a PRIDE project accession for metadata, dataset DOI and linked papers.",
         {"accession": {"type": "string", "maxLength": 14}}, ["accession"]),
]


def project(value):
    return accession(value, r"(?:PXD|PRD)[0-9]{6,11}", "PXD000001")


def labels(values):
    # Search returns labels, while project details return vocabulary terms.
    names = [clean(v.get("name") if isinstance(v, dict) else v, 150) for v in values or []]
    return list(dict.fromkeys(filter(None, names)))[:12]


def record(item, expected=None):
    key = project(item["accession"])
    if expected and expected != key:
        raise ValueError("PRIDE returned a different project.")
    limit = 2000 if expected else 500
    summary = clean(item.get("projectDescription"), limit + 1)
    row = {"accession": key, "title": clean(item.get("title")),
           "url": "https://www.ebi.ac.uk/pride/archive/projects/" + key,
           "summary": summary[:limit], "summary_truncated": len(summary) > limit,
           "published": clean(item.get("publicationDate")), "dataset_doi": clean(item.get("doi")) or None,
           "organisms": labels(item.get("organisms")), "experiment_types": labels(item.get("experimentTypes"))}
    if expected:
        papers = []
        for ref in item.get("references") or []:
            pmid = str(ref.get("pubmedID", ""))
            papers.append({"pmid": pmid if re.fullmatch(r"[1-9][0-9]{0,9}", pmid) else None,
                           "doi": clean(ref.get("doi")) or None, "citation": clean(ref.get("referenceLine"))})
        row.update(publications=papers[:12], publications_truncated=len(papers) > 12,
                   license=clean(item.get("license")) or None)
    return row


def invoke(name, args):
    if name == "get_dataset":
        key = project(args["accession"])
        return {"source": "PRIDE", "records": [record(client.get(BASE + "projects/" + key), key)]}
    limit = args.get("limit", 5)
    start = offset(args)
    if start % limit:
        raise ValueError("Keep the original limit when paging.")
    query = urlencode({"keyword": args["query"], "pageSize": limit, "page": start // limit})
    items, headers = client.get(BASE + "search/projects?" + query, with_headers=True)
    return {"source": "PRIDE", "records": [record(item) for item in items[:limit]],
            **page_info(start, limit, headers.get("total_records"))}


if __name__ == "__main__":
    serve("pride", TOOLS, invoke, "0.1.0")
