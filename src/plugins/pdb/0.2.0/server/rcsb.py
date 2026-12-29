#!/usr/bin/env python3
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlencode

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from literature_mcp import Catalog, PAGE, choice, string, page, require, identifiers
from literature_mcp import Client, SEARCH, accession, clean, offset, page_info, serve, tool

client = Client("search.rcsb.org", interval=0.25, use_certifi=True)
catalog = Client("data.rcsb.org", interval=0.25, use_certifi=True)
FIELDS = """rcsb_id struct{title} rcsb_accession_info{initial_release_date} exptl{method}
rcsb_entry_info{resolution_combined} rcsb_primary_citation{title pdbx_database_id_DOI pdbx_database_id_PubMed}"""
TOOLS = [
    tool("search_structures", "Search the RCSB Protein Data Bank by keyword. Returns PDB IDs, titles, "
         "experimental metadata and available publication links.", SEARCH, ["query"]),
    tool("get_structure", "Look up metadata and the primary paper for up to ten comma-separated PDB IDs.",
         {"pdb_id": {"type": "string", "maxLength": 130}}, ["pdb_id"]),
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


def entries(ids, *, allow_missing=False):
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
    if not allow_missing and len(found) != len(ids):
        raise ValueError("One or more PDB entries were not found. Check the IDs.")
    return [found[key] for key in ids if key in found]


def base_invoke(name, args):
    if name == "get_structure":
        keys = identifiers(args["pdb_id"], pdb_id)
        rows = entries(keys, allow_missing=len(keys) > 1)
        found = {row["pdb_id"] for row in rows}
        missing = {"missing_ids": [key for key in keys if key not in found]} if len(keys) > 1 else {}
        return {"source": "RCSB PDB", "records": rows, **missing}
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


api = Catalog()

@api.register({"pdb_id": string("PDB identifier, e.g. 4HHB.", 12),
               "component": choice("entities", "ligands"), **PAGE}, ["pdb_id", "component"])
def list_components(args):
    """Look up polymer entities or nonpolymer components (including ligands) of an experimental structure."""
    key = pdb_id(args["pdb_id"])
    query = """query Components($id:String!){
      entry(entry_id:$id){
        rcsb_id
        polymer_entities{rcsb_id rcsb_polymer_entity{pdbx_description}
          entity_poly{rcsb_sample_sequence_length type}}
        nonpolymer_entities{rcsb_id nonpolymer_comp{chem_comp{id name formula}}}
      }
    }"""
    data = catalog.graphql("/graphql", query, id=key)
    entry = require(data.get("entry"), "No structures found for this PDB ID.")
    require(entry["rcsb_id"] == key, "RCSB returned a different entry.")
    if args["component"] == "entities":
        rows = [{"entity_id": row["rcsb_id"], "description": row["rcsb_polymer_entity"]["pdbx_description"],
                 "length": row["entity_poly"]["rcsb_sample_sequence_length"], "type": row["entity_poly"]["type"]}
                for row in entry.get("polymer_entities") or []]
    else:
        rows = [{"entity_id": row["rcsb_id"], **row["nonpolymer_comp"]["chem_comp"]}
                for row in entry.get("nonpolymer_entities") or [] if row.get("nonpolymer_comp")]
    return page("RCSB PDB", rows, args, pdb_id=key)



base_tools = frozenset(spec["name"] for spec in TOOLS)
TOOLS.extend(api.tools)


def invoke(name, args):
    if name in base_tools:
        return base_invoke(name, args)
    return api.invoke(name, args)


if __name__ == "__main__":
    serve("pdb", TOOLS, invoke, "0.2.0")
