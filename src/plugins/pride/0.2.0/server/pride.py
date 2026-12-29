#!/usr/bin/env python3
import re
import sys
from pathlib import Path
from urllib.parse import urlencode

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from literature_mcp import Catalog, PAGE, NotFound, identifiers, string, records, pick, page_number, require
from literature_mcp import Client, SEARCH, accession, clean, offset, page_info, serve, tool

client = Client("www.ebi.ac.uk", interval=0.45, timeout=38)
BASE = "/pride/ws/archive/v3/"
TOOLS = [
    tool("search_datasets", "Search the PRIDE Archive for public proteomics datasets by keyword.",
         SEARCH, ["query"]),
    tool("get_dataset", "Look up PRIDE projects by one to three comma-separated PXD or PRD accessions. Returns metadata, dataset DOIs and linked papers.",
         {"accession": {"type": "string", "maxLength": 48}}, ["accession"]),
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


def base_invoke(name, args):
    if name == "get_dataset":
        keys = identifiers(args["accession"], project, 3)
        rows, missing = [], []
        for key in keys:
            try:
                rows.append(record(client.get(BASE + "projects/" + key), key))
            except NotFound:
                if len(keys) == 1:
                    raise
                missing.append(key)
        return records("PRIDE", rows, **({"missing_ids": missing} if len(keys) > 1 else {}))
    limit = args.get("limit", 5)
    start = offset(args)
    if start % limit:
        raise ValueError("Keep the original limit when paging.")
    query = urlencode({"keyword": args["query"], "pageSize": limit, "page": start // limit})
    items, headers = client.get(BASE + "search/projects?" + query, with_headers=True)
    return {"source": "PRIDE", "records": [record(item) for item in items[:limit]],
            **page_info(start, limit, headers.get("total_records"))}


api = Catalog()

@api.register({"project": string("PRIDE project ID, e.g. PXD005248.", 14),
               "contains": string("Optional keyword to match within a page, e.g. hemoglobin."),
               **PAGE}, ["project"])
def project_proteins(args):
    """Browse the proteins indexed for a PRIDE project. With a keyword, filter each page of up to 100 proteins and follow next_cursor even on an empty page."""
    key = project(args["project"])
    size, cursor = args.get("limit", 5), args.get("cursor")
    if cursor:
        require(re.fullmatch(r"(?:[0-9]{1,14},[a-zA-Z0-9_.-]{1,90})?(?::[0-9]{1,2})?", cursor), "Invalid PRIDE protein cursor.")
    after, _, skip = (cursor or "").partition(":")
    term = args.get("contains", "").casefold()
    count = 100 if term else size
    data = client.get(BASE + "proteins/project/" + key, params={"size": count, "after": after or None})
    require(data["project"] == key, "PRIDE returned a different project.")
    fields = "accession entry_name gene protein_name organism taxid reviewed n_datasets"
    rows = []
    for index, item in enumerate(data["proteins"]):
        if index < int(skip or 0):
            continue
        row = pick(item, fields)
        if not term or any(term in str(v).casefold() for v in row.values()):
            rows.append((index, row))
    # Continue within the same API page when more matches remain.
    token = f"{after}:{rows[size][0]}" if len(rows) > size else data.get("next")
    return records("PRIDE", [row for _, row in rows[:size]], project=key, indexed_total=int(data["total"]),
                   **({"next_cursor": token} if token else {}))


@api.register({"accession": string("UniProt accession, e.g. P69905.", 14), **PAGE}, ["accession"])
def projects_for_protein(args):
    """Find PRIDE datasets for a UniProt accession. Returns evidence tiers and reported peptide counts."""
    key = accession(args["accession"], r"[A-Z][A-Z0-9]{5,9}(?:-\d{1,2})?", "P69905")
    number, size = page_number(args)
    data = client.get(BASE + f"proteins/{key}/datasets", params={"size": size, "page": number})
    require(data["accession"] == key, "PRIDE returned a different accession.")
    fields = "project tier peptide_count unique_peptide_count psm_count dataset_year evidence_sources"
    return records("PRIDE", [pick(row, fields) for row in data["datasets"][:size]], accession=key,
                   **page_info(offset(args), size, data["total"]))



base_tools = frozenset(spec["name"] for spec in TOOLS)
TOOLS.extend(api.tools)


def invoke(name, args):
    if name in base_tools:
        return base_invoke(name, args)
    return api.invoke(name, args)


if __name__ == "__main__":
    serve("pride", TOOLS, invoke, "0.2.0")
