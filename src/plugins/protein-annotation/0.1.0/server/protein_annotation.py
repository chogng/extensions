#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import re
from urllib.parse import parse_qs, urlsplit
from literature_mcp import (Catalog, Client, NotFound, PAGE, SEARCH, accession, choice, clean, identifiers,
                            integer, page, pick, records, require, serve, string)

api = Catalog()
ebi = Client("www.ebi.ac.uk", interval=0.55, timeout=42, max_bytes=5*1024*1024)
atlas = Client("www.proteinatlas.org", interval=1, timeout=30, max_bytes=6*1024*1024)
network = Client("version-12-0.string-db.org", interval=1, timeout=32)
PREFIX = "/interpro/api/"
SOURCE = "InterPro"
STRING = "STRING v12.0"


def interpro_list(path, args, query=None):
    size, cursor = args.get("limit", 5), args.get("cursor")
    require(not cursor or re.fullmatch(r"[A-Za-z0-9_=+/-]+", cursor), "Invalid InterPro cursor.")
    data = ebi.get(PREFIX + path + "/", params={"page_size": size, "cursor": cursor, "search": query})
    info = {"total": data["count"]}
    # Follow only an opaque cursor, never a response-supplied request URL.
    token = parse_qs(urlsplit(data.get("next") or "").query).get("cursor")
    if token:
        info["next_cursor"] = token[0]
    rows = []
    for item in data["results"][:size]:
        row = pick(item["metadata"], "accession name type integrated source_database is_reference taxonomy "
                   "source_organism length")
        if item.get("proteins"):
            row["regions"] = [pick(pos, "start end") for hit in item["proteins"]
                              for loc in hit.get("entry_protein_locations") or []
                              for pos in loc.get("fragments", [])][:40]
        rows.append(row)
    return records(SOURCE, rows, **info)


@api.register({**SEARCH, "database": choice("interpro", "pfam", "clans")}, ["query", "database"])
def search_families(args):
    """Search InterPro entries, Pfam families or Pfam clans by keyword. For exact IDs use get_family."""
    path = {"interpro": "entry/interpro", "pfam": "entry/pfam", "clans": "set/pfam"}[args["database"]]
    try:
        return interpro_list(path, args, args["query"])
    except NotFound:
        return records(SOURCE, [], total=0)


@api.register({"identifier": string("InterPro, Pfam or clan ID, e.g. IPR000971, PF00042 or CL0001.")}, ["identifier"])
def get_family(args):
    """Resolve an InterPro or Pfam ID. Clan records include a sample of member families and their total count."""
    key = accession(args["identifier"], r"(?:IPR\d{6}|(?:CL\d{4}|PF\d{5}))", "IPR000971")
    route = {"IP": "entry/interpro/", "PF": "entry/pfam/", "CL": "set/pfam/"}[key[:2]]
    item = ebi.get(PREFIX + route + key.lower() + "/")["metadata"]
    require(item["accession"] == key, "InterPro returned a different ID.")
    row = pick(item, "accession name type source_database counters integrated")
    desc = item.get("description") or ""
    if isinstance(desc, list):
        desc = " ".join(d.get("text", "") for d in desc)
    row["description"] = clean(re.sub(r"<[^>]+>", " ", desc), 1400)
    if route == "set/pfam/":
        nodes = item["relationships"]["nodes"]
        row.update(members=[pick(v, "accession name type") for v in nodes[:24]], member_count=len(nodes))
    return records(SOURCE, [row])


@api.register({"view": choice("domains", "proteins", "proteomes"),
               "identifier": string("UniProt ID for domains or Pfam ID for proteins or proteomes."), **PAGE},
              ["view", "identifier"])
def family_membership(args):
    """List domain annotations along a UniProt entry, or browse reviewed proteins and proteomes containing a Pfam family."""
    view = args["view"]
    if view == "domains":
        key = accession(args["identifier"], r"[A-Z0-9]{6,10}", "P69905")
        route = "entry/interpro/protein/uniprot/" + key.lower()
    else:
        key = accession(args["identifier"], r"PF\d{5}", "PF00042")
        group = "protein/reviewed" if view == "proteins" else "proteome/uniprot"
        route = group + "/entry/pfam/" + key.lower()
    return interpro_list(route, args)


@api.register(SEARCH, ["query"])
def search_atlas(args):
    """Search the Human Protein Atlas by gene or protein name and obtain Ensembl IDs for atlas_gene."""
    data = atlas.get("/api/search_download.php", params={"search": args["query"], "format": "json",
                     "columns": "g,eg,gd"})
    rows = [pick(v, "Gene Ensembl") | {"description": clean(v.get("Gene description"))} for v in data]
    return page("Human Protein Atlas", rows, args)


@api.register({"ensembl_id": string("Human Ensembl gene ID without a version.", 15)}, ["ensembl_id"])
def atlas_gene(args):
    """Look up a Human Protein Atlas gene profile and its reported tissue and cellular annotations."""
    key = accession(args["ensembl_id"], r"ENSG\d{11}", "ENSG00000198125")
    item = atlas.get("/" + key + ".json")
    require(item["Ensembl"] == key, "The Atlas returned a different gene.")
    fields = ["Gene", "Ensembl", "Gene description", "Protein class", "RNA tissue specificity", "RNA tissue distribution",
              "RNA tissue specific nTPM", "Subcellular main location", "Protein evidence", "Protein tissue specificity"]
    return records("Human Protein Atlas", [{field: item[field] for field in fields if field in item}])


@api.register({"view": choice("map", "network", "similarity", "best_hits"),
               "proteins": string("One to ten comma-separated protein symbols or STRING IDs.", 360),
               "species": integer(1, 99999999, "Source taxonomy ID, default 9606 (human)."),
               "target_species": integer(1, 99999999, "Optional target taxonomy ID for best_hits."), **PAGE},
              ["view", "proteins"])
def protein_network(args):
    """Map symbols in STRING, retrieve functional association edges or compare homology scores and best matches. Scores for associations do not imply direct physical binding."""
    view, source = args["view"], args.get("species", 9606)
    require("target_species" not in args or view == "best_hits", "Use target_species with best_hits.")
    ids = identifiers(args["proteins"], lambda v: require(re.fullmatch(r"[\w.:-]{1,80}", v), "Invalid symbol.")[0])
    require(view not in ("network", "similarity") or len(ids) > 1, "Supply at least two proteins.")
    route = {"map": "get_string_ids", "network": "network", "similarity": "homology", "best_hits": "homology_best"}[view]
    params = {"identifiers": "\r".join(ids), "species": source, "caller_identity": "AshResearch"}
    if view == "map":
        params["limit"] = 1
    if "target_species" in args:
        params["species_b"] = args["target_species"]
    rows = network.get(f"/api/json/{route}", params=params)
    require(isinstance(rows, list), "STRING could not resolve these proteins.")
    return page(STRING, rows, args, source_taxon=source)


TOOLS = api.tools
invoke = api.invoke

if __name__ == "__main__":
    serve("protein-annotation", TOOLS, invoke, "0.1.0")
