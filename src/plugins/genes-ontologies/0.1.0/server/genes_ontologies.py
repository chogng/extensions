#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import re
from literature_mcp import (Catalog, Client, PAGE, SEARCH, accession, choice, clean, offset, page, page_info,
                            page_number, pick, records, require, serve, string)

api = Catalog()
mygene = Client("mygene.info", interval=0.3)
ebi = Client("www.ebi.ac.uk", interval=0.5, timeout=36)
reactome = Client("reactome.org", interval=0.5)
ONTOLOGY = string("OLS ontology name such as go, hp or mondo.", 40)
PRODUCT = string("UniProt accession such as P69905.", 16)


@api.register({**SEARCH, "species": string("Species name or taxonomy ID, defaults to human.", 60)}, ["query"])
def search_genes(args):
    """Find gene symbols, aliases, Entrez IDs, Ensembl IDs and annotation summaries in MyGene.info."""
    size, start = args.get("limit", 5), offset(args)
    data = mygene.get("/v3/query", params={"q": args["query"], "species": args.get("species", "human"),
                      "fields": "symbol,name,entrezgene,taxid,alias,ensembl.gene,summary,type_of_gene",
                      "size": size, "from": start})
    rows = []
    for item in data["hits"][:size]:
        row = pick(item, "_id symbol name entrezgene taxid ensembl type_of_gene")
        aliases = item.get("alias") or []
        row.update(aliases=[aliases] if isinstance(aliases, str) else aliases[:20],
                   summary=clean(item.get("summary"), 800), url="https://mygene.info/v3/gene/" + item["_id"])
        rows.append(row)
    return records("MyGene.info", rows, **page_info(start, size, data["total"]))


def ontology(value):
    return require(re.fullmatch(r"[a-z0-9_-]+", value.lower()), "Expected an OLS ontology name.")[0]


def term_record(item):
    row = pick(item, "obo_id short_form label iri ontology_name is_obsolete term_replaced_by has_children")
    description = item.get("description") or []
    row["description"] = clean(description if isinstance(description, str) else " ".join(description), 1000)
    row["synonyms"] = (item.get("synonyms") or item.get("related_synonyms") or [])[:10]
    return row


@api.register({"view": choice("catalog", "search", "term"), "query": SEARCH["query"], "ontology": ONTOLOGY, **PAGE},
              ["view"])
def ontology_terms(args):
    """Browse the OLS ontology catalog, search term labels or look up an exact OBO identifier such as GO:0008150. For terms in another ontology supply its short name."""
    view = args["view"]
    number, size = page_number(args)
    query = args.get("query")
    prefix = ontology(args["ontology"]) if "ontology" in args else None
    source = "EMBL-EBI OLS"
    if view == "catalog":
        require(not query and not prefix, "Omit ontology and query when listing the catalog.")
        data = ebi.get("/ols4/api/ontologies", params={"size": size, "page": number})
        rows = [{**pick(s, "ontologyId version numberOfTerms updated"), "title": s["config"].get("title")}
                for s in data.get("_embedded", {}).get("ontologies", [])[:size]]
        return records(source, rows, **page_info(number*size, size, data["page"]["totalElements"]))
    require(query, "Include a query.")
    if view == "term":
        require(re.fullmatch(r"[A-Za-z0-9_-]+:[A-Za-z0-9_.-]+", query), "Expected a term ID like GO:0008150.")
        key = prefix or ontology(query.split(":")[0])
        data = ebi.get(f"/ols4/api/ontologies/{key}/terms", params={"obo_id": query})
        rows = [term_record(t) for t in data.get("_embedded", {}).get("terms", []) if t.get("obo_id") == query]
        return page(source, rows, args)
    data = ebi.get("/ols4/api/search", params={"q": query, "ontology": prefix, "type": "class",
                   "rows": size, "start": number * size})["response"]
    return records(source, [term_record(t) for t in data["docs"][:size]],
                   **page_info(number*size, size, data["numFound"]))


@api.register({"accession": PRODUCT, "view": choice("annotations", "pathways"), **PAGE}, ["accession", "view"])
def protein_links(args):
    """Map a UniProt accession to QuickGO annotations and evidence codes or Reactome pathways and stable IDs."""
    key = accession(args["accession"], r"[A-Z0-9]{6,10}(?:-\d{1,2})?", "P69905")
    if args["view"] == "pathways":
        data = reactome.get("/ContentService/data/mapping/UniProt/" + key + "/pathways", allow_empty=True) or []
        rows = [{**pick(t, "stId displayName speciesName isInDisease isInferred"),
                 "url": "https://reactome.org/content/detail/" + t["stId"]} for t in data]
        return page("Reactome", rows, args, accession=key)
    number, size = page_number(args, 1)
    data = ebi.get("/QuickGO/services/annotation/search",
                   params={"geneProductId": "UniProtKB:" + key, "limit": size, "page": number})
    fields = "geneProductId symbol goId goName goAspect qualifier goEvidence evidenceCode reference taxonId assignedBy"
    rows = [pick(t, fields) for t in data["results"][:size]]
    return records("QuickGO", rows, **page_info((number-1)*size, size, data["numberOfHits"]))


TOOLS = api.tools
invoke = api.invoke

if __name__ == "__main__":
    serve("genes-ontologies", TOOLS, invoke, "0.1.0")
