#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import re
from functools import lru_cache
from literature_mcp import Catalog, Client, PAGE, SEARCH, choice, clean, page, pick, require, serve, string

api = Catalog()
client = Client("cellguide.cellxgene.cziscience.com", interval=0.4, max_bytes=10*1024*1024, timeout=30)
SOURCE = "CZ CELLxGENE CellGuide"
CELL = string("Cell Ontology ID, for example CL:0000236 for a B cell.", 12)


@lru_cache(maxsize=1)
def snapshot():
    key = client.get("/latest_snapshot_identifier", text=True).strip()
    require(re.fullmatch(r"[0-9]{9,13}", key), "Unexpected CellGuide snapshot.")
    return key


@lru_cache(maxsize=3)
def index(resource):
    return client.get(f"/{snapshot()}/{resource}.json")


def cell_id(value):
    key = value.upper().replace("_", ":")
    require(re.fullmatch(r"CL:\d{7}", key), "Expected a Cell Ontology ID like CL:0000236.")
    return key


@api.register(SEARCH, ["query"])
def search_cell_types(args):
    """Search human cell types by name, synonym or CL identifier. Exact names and IDs rank first."""
    query = args["query"].casefold().strip()
    hits = []
    for row in index("celltype_metadata").values():
        labels = [row["name"], row["id"], *(row.get("synonyms") or [])]
        folded = [v.casefold() for v in labels]
        if any(query in v for v in folded):
            hits.append((query not in folded, row["name"], row))
    rows = [{"cell_id": item["id"], "name": item["name"], "description": clean(item.get("clDescription"), 600)}
            for _, _, item in sorted(hits, key=lambda x: (x[0], x[1], x[2]["id"]))]
    return page(SOURCE, rows, args, snapshot=snapshot())


@api.register({"cell_id": CELL, "view": choice("description", "tissues", "collections"), **PAGE}, ["cell_id", "view"])
def get_cell_type(args):
    """Read the Cell Ontology definition, linked human tissues or source collections and publications for a cell type."""
    key = cell_id(args["cell_id"])
    name = index("celltype_metadata").get(key)
    require(name, "Unknown Cell Ontology ID in this release.")
    view = args["view"]
    if view == "description":
        rows = [{"name": name["name"], "description": clean(name.get("clDescription"), 2200),
                 "synonyms": (name.get("synonyms") or [])[:24]}]
    elif view == "tissues":
        tissues = index("tissue_metadata")
        ids = index("ontology_tree/NCBITaxon_9606/celltype_to_tissue_mapping").get(key, [])
        rows = [{"id": i, "name": tissues.get(i, {}).get("name")} for i in ids]
    else:
        data = client.get(f"/{snapshot()}/source_collections/{key.replace(':','_')}.json")
        rows = []
        for record in data:
            row = pick(record, "collection_name collection_url publication_title publication_url")
            for kind in ("organism", "tissue", "disease"):
                row[kind] = [clean(item.get("label")) for item in (record.get(kind) or [])[:8]]
            rows.append(row)
    return page(SOURCE, rows, args, snapshot=snapshot(), cell_id=key)


@api.register({"cell_id": CELL, "source": choice("canonical", "computational"),
               "tissue": string("Exact tissue, e.g. brain. Omit for all."), **PAGE}, ["cell_id", "source"])
def marker_genes(args):
    """Find reported marker genes by cell type. Separate curated markers from computed associations and include the reported organism and tissue when available."""
    key = cell_id(args["cell_id"])
    source = args["source"]
    data = client.get(f"/{snapshot()}/{source}_marker_genes/{key.replace(':', '_')}.json")
    rows = []
    for item in data:
        dims = item.get("groupby_dims") or {}
        tissue = item.get("tissue") or dims.get("tissue_ontology_term_label")
        if "tissue" in args and clean(tissue).casefold() != args["tissue"].casefold():
            continue
        row = pick(item, "symbol name marker_score specificity gene_ontology_term_id publication")
        rows.append({**row, "tissue": tissue, "organism": dims.get("organism_ontology_term_label")})
    return page(SOURCE, rows, args, cell_id=key, snapshot=snapshot(), method=source)


TOOLS = api.tools
invoke = api.invoke

if __name__ == "__main__":
    serve("cellguide", TOOLS, invoke, "0.1.0")
