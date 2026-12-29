#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import re
from literature_mcp import (Catalog, Client, PAGE, SEARCH, accession, choice, identifiers, offset, page,
                            page_info, pick, records, require, serve, string)

api = Catalog()
gnomad = Client("gnomad.broadinstitute.org", interval=1.0, timeout=40, max_bytes=10*1024*1024)
ncbi = Client("eutils.ncbi.nlm.nih.gov", interval=0.42, timeout=28, max_bytes=5*1024*1024)
GNOMAD = "gnomAD v4"
REGION = string("GRCh38 region such as 11:5226990-5227010. At most 100 kb.", 32)
ALLELE = string("Variant ID without chr, e.g. 11-5227002-T-A.", 200)
VIEWS = {
    "small": "variants(dataset:gnomad_r4){variant_id rsids consequence joint{ac an}}",
    "structural": "structural_variants(dataset:gnomad_sv_r4){variant_id chrom pos end type ac an af major_consequence}",
    "mitochondrial": "mitochondrial_variants(dataset:gnomad_r4){variant_id rsids pos ac_het ac_hom an max_heteroplasmy}",
    "clinvar": "clinvar_variants{variant_id clinvar_variation_id clinical_significance gold_stars review_status}",
}


def interval(value):
    match = re.fullmatch(r"(?:chr)?([1-9]|1[0-9]|2[0-2]|X|Y|M):([1-9]\d{0,8})-([1-9]\d{0,8})", value, re.I | re.ASCII)
    require(match and 0 <= int(match[3]) - int(match[2]) < 100000, REGION["description"])
    return match[1].upper(), int(match[2]), int(match[3])


def allele(value):
    return accession(value, r"(?:[1-9]|1\d|2[0-2]|X|Y|M)-[1-9]\d{0,8}-[ACTG]+-[ACTG]+", "11-5227002-T-A")


def symbol(value):
    return accession(value, r"[A-Z0-9][A-Z0-9.-]{0,39}", "HBB")


@api.register(SEARCH, ["query"])
def search_variants(args):
    """Resolve an rsID or variant ID prefix to matching gnomAD v4 variant IDs, which can represent different alleles."""
    data = gnomad.graphql("/api", """query Find($q:String!){
      variant_search(query:$q,dataset:gnomad_r4){variant_id}}""", q=args["query"])
    return page(GNOMAD, data["variant_search"], args, reference="GRCh38")


@api.register({"id": string("A GRCh38 variant ID or case-sensitive structural ID from variants_in_locus.", 200),
               "kind": choice("small", "structural", "mitochondrial")}, ["id"])
def get_variant(args):
    """Look up a single gnomAD variant, including allele counts and denominators. For an rsID resolve the allele first."""
    key, kind = args["id"], args.get("kind", "small")
    if kind == "structural":
        require(re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}", key), "Invalid structural ID.")
        query = """query SV($id:String!){row:structural_variant(variantId:$id,dataset:gnomad_sv_r4){
            variant_id chrom pos end type ac an af length filters major_consequence}}"""
    elif kind == "mitochondrial":
        key = allele(key)
        require(key.startswith("M-"), "Expected a mitochondrial ID starting with M-.")
        query = """query Mito($id:String!){row:mitochondrial_variant(variant_id:$id,dataset:gnomad_r4){
            variant_id pos ac_het ac_hom an max_heteroplasmy}}"""
    else:
        key = allele(key)
        query = """query Small($id:String!){row:variant(variantId:$id,dataset:gnomad_r4){
            variant_id rsids joint{ac an homozygote_count filters} exome{ac an} genome{ac an}}}"""
    row = gnomad.graphql("/api", query, id=key)["row"]
    return records(GNOMAD, [row] if row else [], reference="GRCh38")


@api.register({"gene": string("Gene symbol such as HBB."), "region": REGION,
               "kind": choice(*VIEWS), **PAGE}, ["kind"])
def variants_in_locus(args):
    """Page through gnomAD small, structural or mitochondrial variants, or its ClinVar snapshot, for exactly one gene or GRCh38 interval. Use short intervals for large genes."""
    require(("gene" in args) != ("region" in args), "Supply one gene symbol or one region.")
    # The selection comes from the closed table above. Query values are GraphQL variables.
    fields = VIEWS[args["kind"]]
    if "gene" in args:
        query = """query GeneLocus($gene:String!){
            locus:gene(gene_symbol:$gene,reference_genome:GRCh38){rows:""" + fields + "}}"
        target = gnomad.graphql("/api", query, gene=symbol(args["gene"]))
    else:
        chrom, start, stop = interval(args["region"])
        query = """query Interval($chrom:String!,$start:Int!,$stop:Int!){
            locus:region(chrom:$chrom,start:$start,stop:$stop,reference_genome:GRCh38){rows:""" + fields + "}}"
        target = gnomad.graphql("/api", query, chrom=chrom, start=start, stop=stop)
    rows = (target["locus"] or {}).get("rows") or []
    return page("ClinVar via gnomAD" if args["kind"] == "clinvar" else GNOMAD, rows, args, reference="GRCh38")


@api.register({"gene": string("Human gene symbol such as HBB.")}, ["gene"])
def gene_constraint(args):
    """Read published gene-level constraint estimates with observed, expected and confidence interval values."""
    row = gnomad.graphql("/api", """query Constraint($symbol:String!){
        gene(gene_symbol:$symbol,reference_genome:GRCh38){gene_id symbol name gnomad_constraint{
        obs_lof exp_lof oe_lof oe_lof_lower oe_lof_upper obs_mis exp_mis oe_mis mis_z pli flags}}}""",
        symbol=symbol(args["gene"]))["gene"]
    return records(GNOMAD, [row] if row else [])


@api.register({"id": ALLELE, "reference": choice("GRCh37", "GRCh38")}, ["id", "reference"])
def liftover_variant(args):
    """Find published gnomAD mappings between GRCh37 source and GRCh38 liftover coordinates. Specify the input build."""
    if args["reference"] == "GRCh37":
        field = "source_variant_id:$id,reference_genome:GRCh37"
    else:
        field = "liftover_variant_id:$id,reference_genome:GRCh38"
    query = ("query Mappings($id:String!){liftover(" + field + ")"
             "{source{variant_id reference_genome} liftover{variant_id reference_genome} datasets}}")
    return records("gnomAD liftover", gnomad.graphql("/api", query, id=allele(args["id"]))["liftover"])


def entrez(db, method, **params):
    return ncbi.get("/entrez/eutils/" + method + ".fcgi",
                    params={"db": db, "tool": "AshResearch", "retmode": "json", **params})


def describe(db, uids, **extras):
    rows = []
    if uids:
        data = entrez(db, "esummary", id=",".join(uids))["result"]
        for key in uids:
            item = data.get(key)
            if not item or item.get("error"):
                continue
            if db == "snp":
                summary = pick(item, "snp_id chrpos chrpos_prev_assm spdi snp_class clinical_significance fxn_class")
                summary["rsid"] = "rs" + str(item["snp_id"])
                summary["genes"] = [pick(v, "name gene_id") for v in item.get("genes", [])[:10]]
            else:
                summary = pick(item, "uid accession_version title record_status protein_change")
                summary["genes"] = [v.get("symbol") for v in item.get("genes", [])[:10]]
                for field in ("germline_classification", "clinical_impact_classification", "oncogenicity_classification"):
                    value = item.get(field) or {}
                    if value.get("description"):
                        summary[field] = pick(value, "description review_status last_evaluated")
                        summary[field]["conditions"] = [v.get("trait_name") for v in value.get("trait_set", [])[:10]]
            rows.append(summary)
    return records("dbSNP" if db == "snp" else "ClinVar", rows, **extras)


@api.register({"database": choice("clinvar", "dbsnp"), "query": string("ClinVar text query or rsID.", 300),
               "region": REGION, **PAGE}, ["database"])
def search_ncbi_variants(args):
    """Search ClinVar by keyword or rsID, or dbSNP by human GRCh38 region. Results reflect submitted database records and are not clinical advice."""
    if args["database"] == "dbsnp":
        require("region" in args and "query" not in args, "Use region for dbSNP.")
        chrom, start, stop = interval(args["region"])
        db, term = "snp", f"{'MT' if chrom == 'M' else chrom}[CHR] AND {start}:{stop}[CHRPOS] AND human[ORGN]"
    else:
        require("query" in args and "region" not in args, "Use query for ClinVar.")
        db, term = "clinvar", args["query"].strip()
        if re.fullmatch(r"rs\d+", term, re.I):
            # Use dbSNP's curated cross-links, not an ambiguous all-fields search.
            first, size = offset(args), args.get("limit", 5)
            linkset = entrez("clinvar", "elink", dbfrom="snp", id=term[2:])["linksets"][0]
            ids = [uid for links in linkset.get("linksetdbs", []) if links["linkname"] == "snp_clinvar"
                   for uid in links["links"]]
            return describe(db, ids[first:first+size], **page_info(first, size, len(ids)))
    first, size = offset(args), args.get("limit", 5)
    result = entrez(db, "esearch", term=term, retstart=first, retmax=size)["esearchresult"]
    require(not any(result.get("errorlist", {}).values()), "Invalid search term.")
    return describe(db, result["idlist"][:size], **page_info(first, size, result["count"]))


@api.register({"database": choice("clinvar", "dbsnp"),
               "ids": string("Up to ten comma-separated ClinVar variation IDs or dbSNP rsIDs.", 200)},
              ["database", "ids"])
def get_ncbi_variants(args):
    """Fetch ClinVar variation summaries by numeric ID or dbSNP summaries by rsID, preserving requested order."""
    db = "clinvar" if args["database"] == "clinvar" else "snp"
    if db == "snp":
        ids = identifiers(args["ids"], lambda v: accession(v, r"rs[1-9]\d{0,11}", "rs334")[2:])
    else:
        ids = identifiers(args["ids"], lambda v: accession(v, r"[1-9]\d{0,11}", "15333"))
    return describe(db, ids)


TOOLS = api.tools
invoke = api.invoke

if __name__ == "__main__":
    serve("variants", TOOLS, invoke, "0.1.0")
