#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import re
from literature_mcp import (Catalog, Client, PAGE, accession, choice, page, page_info, page_number, pick, records,
                            require, serve, string)

api = Catalog()
ebi = Client("www.ebi.ac.uk", interval=0.4, timeout=35, max_bytes=4*1024*1024)
CATALOG = "GWAS Catalog v2"
BASE = "/gwas/rest/api/v2/"
STUDY = "accession_id pubmed_id disease_trait initial_sample_size replication_sample_size snp_count efo_traits full_summary_stats_available"
ASSOCIATION = ("association_id accession_id pubmed_id snp_allele mapped_genes efo_traits locations reported_trait "
               "p_value pvalue_mantissa pvalue_exponent risk_frequency beta or_per_copy ci_lower ci_upper")
PANELS = {
    "finngen": {"name": "FinnGen R12", "build": "GRCh38", "host": "r12.finngen.fi", "index": "/api/phenos"},
    "bbj": {"name": "BioBank Japan PheWeb", "build": "GRCh37", "host": "pheweb.jp", "index": "/api/phenotypes.json"},
}
CLIENTS = {k: Client(v["host"], interval=1.0, timeout=40, max_bytes=15*1024*1024) for k, v in PANELS.items()}
PANEL = choice(*PANELS)
PHENO = "phenocode phenostring category num_cases num_controls num_samples"
STATS = PHENO + " pval beta sebeta af maf n_case n_control n_sample citation"


def rsid(value):
    return accession(value, r"RS[1-9]\d{0,11}", "rs9939609").lower()


def gene(value):
    return accession(value, r"[A-Z0-9][A-Z0-9.-]{0,39}", "HBB")


def trait(term):
    if re.fullmatch(r"[a-zA-Z]+[_:][a-zA-Z]*[0-9]+", term):
        return {"efo_id": term.upper().replace(":", "_")}
    return {"efo_trait": term}


def catalog_page(resource, params, fields, args):
    number, size = page_number(args)
    data = ebi.get(BASE + resource, params={**params, "page": number, "size": size})
    meta = data["page"]
    items = data.get("_embedded", {}).get(resource.replace("-", "_"), [])
    require(meta["number"] == number and (items or not meta["totalElements"] or number >= meta["totalPages"]),
            "Unexpected GWAS Catalog page.")
    return records(CATALOG, [pick(v, fields) for v in items[:size]],
                   **page_info(number*size, size, meta["totalElements"], maximum=99999))


@api.register({"view": choice("traits", "studies", "variant_associations", "gene_associations", "trait_associations"),
               "query": string("Trait name or ontology ID for traits or studies. For associations use the indicated rsID, gene symbol or trait.", 160),
               **PAGE}, ["view", "query"])
def search_gwas(args):
    """Search GWAS Catalog traits and studies, or retrieve published associations by rsID, mapped gene or trait. Associations do not imply causality."""
    view, term = args["view"], args["query"].strip()
    if view == "traits":
        return catalog_page("efo-traits", trait(term), "efo_id efo_trait uri", args)
    if view == "studies":
        return catalog_page("studies", trait(term), STUDY, args)
    if view == "variant_associations":
        params = {"rs_id": rsid(term)}
    elif view == "gene_associations":
        params = {"mapped_gene": gene(term)}
    else:
        params = trait(term)
    return catalog_page("associations", params, ASSOCIATION, args)


@api.register({"id": string("A GWAS study accession (GCST...) or an rsID.")}, ["id"])
def get_gwas_record(args):
    """Look up a GWAS study or a catalogued human variant by accession."""
    if args["id"].upper().startswith("GCST"):
        key = accession(args["id"], r"GCST\d{5,12}", "GCST000392")
        item = ebi.get(BASE + "studies/" + key)
        require(item["accession_id"] == key, "Unmatched study accession.")
        row = pick(item, STUDY + " discovery_ancestry replication_ancestry")
    else:
        key = rsid(args["id"])
        item = ebi.get(BASE + "single-nucleotide-polymorphisms/" + key)
        row = pick(item, "rs_id alleles locations mapped_genes functional_class most_severe_consequence merged")
    return records(CATALOG, [row])


@api.register({"panel": PANEL, "query": string("Optional substring of the phenotype name or code."), **PAGE})
def phenotype_catalog(args):
    """Omit panel to list supported PheWeb sites and reference builds. Select a panel to browse or search its phenotype names and codes."""
    if "panel" not in args:
        require(not args.get("query"), "Specify a panel when searching for phenotypes.")
        return page("PheWeb", [{"panel": k, **pick(v, "name host build")} for k, v in PANELS.items()], args)
    panel = PANELS[args["panel"]]
    data = CLIENTS[args["panel"]].get(panel["index"])
    term = args.get("query", "").casefold()
    rows = [pick(v, PHENO) for v in data
            if any(term in (v.get(k) or "").casefold() for k in ("phenocode", "phenostring"))]
    return page(panel["name"], rows, args, build=panel["build"])


@api.register({"panel": PANEL, "variant": string("Build-specific chromosome-position-ref-alt, e.g. 16-53786615-T-A."),
               "gene": string("FinnGen only. Use a gene symbol instead of variant."), **PAGE}, ["panel"])
def phenotype_associations(args):
    """Find population-level PheWeb statistics for a variant or a FinnGen gene, ordered by p-value. FinnGen uses GRCh38, BioBank Japan uses GRCh37."""
    require(("variant" in args) != ("gene" in args), "Use either gene or variant.")
    key = args["panel"]
    client, panel = CLIENTS[key], PANELS[key]
    if "gene" in args:
        require(key == "finngen", "Gene summaries are supported for FinnGen.")
        locus = gene(args["gene"])
        data = client.get("/api/gene_phenos/" + locus)
        rows = [pick(v["assoc"], STATS) | {"variant": v["variant"].get("varid")} for v in data["phenotypes"]]
    else:
        locus = args["variant"].replace(":", "-").upper()
        require(re.fullmatch(r"(?:[1-9]|1\d|2[0-2]|X|Y)-[1-9]\d{0,8}-[ATCG]+-[ATCG]+", locus, re.ASCII),
                "Expected chromosome-position-ref-alt for the selected build.")
        data = client.get("/api/variant/" + locus)
        items = data.get("results" if key == "finngen" else "phenos")
        require(isinstance(items, list), "No PheWeb statistics for this variant and reference build.")
        rows = [pick(v, STATS) for v in items]
    rows.sort(key=lambda row: row["pval"] if isinstance(row.get("pval"), (int, float)) else 2)
    return page(panel["name"], rows, args, locus=locus, build=panel["build"])


TOOLS = api.tools
invoke = api.invoke

if __name__ == "__main__":
    serve("human-genetics", TOOLS, invoke, "0.1.0")
