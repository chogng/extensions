#!/usr/bin/env python3
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from literature_mcp import identifiers
from literature_mcp import Client, SEARCH, accession, clean, serve, tool

client = Client("rest.uniprot.org", interval=0.3)
BASE = "/uniprotkb/"
FIELDS = "accession,id,protein_name,organism_name,gene_names,reviewed,length"
TOOLS = [
    tool("search_proteins", "Search UniProtKB by protein, gene, organism or UniProt query. "
         "Results include accession numbers and review status.",
         {**SEARCH, "reviewed": {"type": "boolean", "description": "True selects reviewed Swiss-Prot records. "
          "False selects unreviewed TrEMBL records. Omit to include both."}}, ["query"]),
    tool("get_protein", "Look up annotations and PDB links for one to ten comma-separated UniProt accessions.",
         {"accession": {"type": "string", "maxLength": 150}}, ["accession"]),
]


def protein_id(value):
    return accession(value, r"(?:[OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9](?:[A-Z][A-Z0-9]{2}[0-9]){1,2})",
                     "P02144 or A0A024RBG1")


def record(item, expected=None):
    key = protein_id(item["primaryAccession"])
    if expected and expected != key:
        raise ValueError("UniProt returned a different accession. Search for the current primary accession.")
    names = item.get("proteinDescription") or {}
    candidates = [names.get("recommendedName"), *(names.get("submissionNames") or []),
                  *(names.get("alternativeNames") or [])]
    title = next((clean(n["fullName"]["value"]) for n in candidates if n and n.get("fullName")), None)
    organism = item.get("organism") or {}
    genes = [clean(g["geneName"]["value"], 100) for g in item.get("genes") or [] if g.get("geneName")]
    row = {"accession": key, "title": title or clean(item.get("uniProtkbId")) or key,
           "url": f"https://www.uniprot.org/uniprotkb/{key}/entry", "entry_name": clean(item.get("uniProtkbId")),
           "organism": clean(organism.get("scientificName")), "taxonomy_id": organism.get("taxonId"),
           "genes": genes[:12], "reviewed": item["entryType"].startswith("UniProtKB reviewed"),
           "length": (item.get("sequence") or {}).get("length")}
    if expected:
        pdb = [clean(r.get("id"), 12) for r in item.get("uniProtKBCrossReferences") or []
               if r.get("database") == "PDB" and r.get("id")]
        row.update(pdb_ids=pdb[:30], pdb_ids_truncated=len(pdb) > 30)
    return row


def invoke(name, args):
    if name == "get_protein":
        keys = identifiers(args["accession"], protein_id)
        if len(keys) > 1:
            data = client.get(BASE + "accessions", params={
                "accessions": ",".join(keys), "format": "json", "fields": FIELDS + ",xref_pdb"})
            rows = [record(item, protein_id(item["primaryAccession"])) for item in data["results"]]
            found = {row["accession"]: row for row in rows}
            if found.keys() - set(keys):
                raise ValueError("UniProt returned a different accession.")
            return {"source": "UniProtKB", "records": [found[k] for k in keys if k in found],
                    "missing_ids": [k for k in keys if k not in found]}
        key = keys[0]
        path = BASE + key + ".json?" + urlencode({"fields": FIELDS + ",xref_pdb"})
        return {"source": "UniProtKB", "records": [record(client.get(path), key)]}
    limit = args.get("limit", 5)
    expression = args["query"]
    if "reviewed" in args:
        expression = f"({expression}) AND reviewed:{str(args['reviewed']).lower()}"
    params = {"query": expression, "fields": FIELDS, "format": "json", "size": limit}
    if "cursor" in args:
        params["cursor"] = args["cursor"]
    data, headers = client.get(BASE + "search?" + urlencode(params), with_headers=True)
    result = {"source": "UniProtKB", "records": [record(item) for item in data["results"][:limit]]}
    if headers.get("x-total-results"):
        result["total"] = int(headers["x-total-results"])
    # Extract only the cursor. Never request a URL supplied in an HTTP header.
    link = re.search(r'<([^>]+)>;\s*rel="next"', headers.get("link", ""))
    if link:
        cursor = parse_qs(urlsplit(link[1]).query).get("cursor")
        if cursor:
            result["next_cursor"] = cursor[0]
    return result


if __name__ == "__main__":
    serve("uniprot", TOOLS, invoke, "0.2.0")
