#!/usr/bin/env python3
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlencode

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from literature_mcp import Client, SEARCH, accession, clean, offset, page_info, serve, tool

client = Client("search.rcsb.org", interval=0.25, use_certifi=True)
catalog = Client("data.rcsb.org", interval=0.25, use_certifi=True)
FIELDS = """rcsb_id struct{title} rcsb_accession_info{initial_release_date} exptl{method}
rcsb_entry_info{resolution_combined} rcsb_primary_citation{title pdbx_database_id_DOI pdbx_database_id_PubMed}"""
TOOLS = [
    tool("search_structures", "Search the RCSB Protein Data Bank by keyword. Returns PDB IDs, titles, "
         "experimental metadata and available publication links.", SEARCH, ["query"]),
    tool("get_structure", "Look up metadata and the primary paper for an experimental PDB entry by PDB ID.",
         {"pdb_id": {"type": "string", "maxLength": 12}}, ["pdb_id"]),
]


def pdb_id(value):
    key = accession(value, r"(?:[1-9][A-Z0-9]{3}|PDB_[A-Z0-9]{8})", "4HHB or pdb_00004hhb")
    return key[-4:] if re.fullmatch(r"PDB_0000[1-9][A-Z0-9]{3}", key) else key


def record(item):
    key = pdb_id(item["rcsb_id"])
    cite = item.get("rcsb_primary_citation") or {}
    pmid = cite.get("pdbx_database_id_PubMed")
    info = item.get("rcsb_entry_info") or {}
    release = (item.get("rcsb_accession_info") or {}).get("initial_release_date")
    return {"pdb_id": key, "title": clean((item.get("struct") or {}).get("title")),
            "url": "https://www.rcsb.org/structure/" + key, "released": clean(release)[:10] or None,
            "methods": [clean(e.get("method")) for e in (item.get("exptl") or [])[:8]],
            "resolution_angstrom": (info.get("resolution_combined") or [])[:8],
            "publication": {"title": clean(cite.get("title")), "doi": clean(cite.get("pdbx_database_id_DOI")) or None,
                            "pmid": str(pmid) if pmid else None} if cite else None}


def entries(ids):
    if not ids:
        return []
    # Both user-supplied and search IDs have been validated. Only the ID list varies.
    query = "{entries(entry_ids:" + json.dumps(ids) + "){" + FIELDS + "}}"
    result = catalog.get("/graphql?" + urlencode({"query": query}))
    if result.get("errors"):
        raise ValueError("RCSB could not retrieve the entry metadata.")
    found = {}
    for item in result["data"]["entries"] or []:
        if item is None:
            continue
        row = record(item)
        if row["pdb_id"] not in ids:
            raise ValueError("RCSB returned a different PDB entry.")
        found[row["pdb_id"]] = row
    if len(found) != len(ids):
        raise ValueError("One or more PDB entries were not found. Check the IDs.")
    return [found[key] for key in ids]


def invoke(name, args):
    if name == "get_structure":
        return {"source": "RCSB PDB", "records": entries([pdb_id(args["pdb_id"])])}
    limit = args.get("limit", 5)
    start = offset(args)
    request = {"query": {"type": "terminal", "service": "full_text", "parameters": {"value": args["query"]}},
               "return_type": "entry", "request_options": {"paginate": {"start": start, "rows": limit}}}
    query = urlencode({"json": json.dumps(request, separators=(",", ":"))})
    data = client.get("/rcsbsearch/v2/query?" + query, allow_empty=True)
    if data is None:
        return {"source": "RCSB PDB", "records": [], "total": 0}
    ids = [pdb_id(hit["identifier"]) for hit in data["result_set"][:limit]]
    return {"source": "RCSB PDB", "records": entries(ids), **page_info(start, limit, data["total_count"])}


if __name__ == "__main__":
    serve("pdb", TOOLS, invoke, "0.1.0")
