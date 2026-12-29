#!/usr/bin/env python3
import sys
from pathlib import Path
from urllib.parse import urlencode

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from literature_mcp import Client, SEARCH, accession, clean, offset, page_info, serve, tool

client = Client("www.ebi.ac.uk", interval=0.25, timeout=24)
FIELDS = "molecule_chembl_id,pref_name,molecule_type,max_phase,first_approval"
BASE = "/chembl/api/data/molecule/"
TOOLS = [
    tool("search_compounds", "Search public ChEMBL molecule records by name or synonym and get ChEMBL IDs.",
         SEARCH, ["query"]),
    tool("get_compound", "Look up one ChEMBL molecule by its CHEMBL identifier, including synonyms and "
         "recorded development phase. Phase alone does not establish a current approval.",
         {"chembl_id": {"type": "string", "maxLength": 18}}, ["chembl_id"]),
]


def chembl_id(value):
    return accession(value, r"CHEMBL[1-9][0-9]{0,11}", "CHEMBL25")


def record(item, expected=None):
    key = chembl_id(item["molecule_chembl_id"])
    if expected and expected != key:
        raise ValueError("ChEMBL returned a different molecule.")
    row = {"chembl_id": key, "title": clean(item.get("pref_name")) or key,
           "url": "https://www.ebi.ac.uk/chembl/explore/compound/" + key,
           "molecule_type": clean(item.get("molecule_type")), "max_phase": item.get("max_phase"),
           "first_approval_year": item.get("first_approval")}
    if expected:
        names = {}
        for entry in item.get("molecule_synonyms") or []:
            name = clean(entry.get("molecule_synonym") or entry.get("synonyms"), 150)
            if name and name.casefold() != row["title"].casefold():
                names.setdefault(name.casefold(), name)
        row.update(synonyms=list(names.values())[:20], synonyms_truncated=len(names) > 20)
    return row


def invoke(name, args):
    if name == "get_compound":
        key = chembl_id(args["chembl_id"])
        path = BASE + key + ".json?" + urlencode({"only": FIELDS + ",molecule_synonyms"})
        return {"source": "ChEMBL", "records": [record(client.get(path), key)]}
    limit = args.get("limit", 5)
    start = offset(args)
    query = urlencode({"q": args["query"], "limit": limit, "offset": start, "only": FIELDS})
    data = client.get(BASE + "search.json?" + query)
    return {"source": "ChEMBL", "records": [record(item) for item in data["molecules"][:limit]],
            **page_info(start, limit, data["page_meta"]["total_count"])}


if __name__ == "__main__":
    serve("chembl", TOOLS, invoke, "0.1.0")
