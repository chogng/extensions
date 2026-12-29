#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import re
from statistics import fmean, median
from literature_mcp import (Catalog, Client, PAGE, choice, page_info, page_number, pick, records,
                            require, serve, string)

api = Catalog()
client = Client("gtexportal.org", interval=0.55, timeout=35, max_bytes=5*1024*1024)
DATASET = choice("gtex_v10", "gtex_v8", description="Default v10 except for the v8 cross-tissue meta-analysis.")
GENE = string("Versioned GENCODE ID returned by resolve_genes for the same dataset.", 32)
TISSUE = string("Tissue ID such as Muscle_Skeletal, from the catalog.", 96)
VARIANT = string("GTEx GRCh38 variant ID as returned by the association table.", 150)
BASE = "/api/v2/"


def fetch(path, args, fields, **filters):
    number, size = page_number(args)
    data = client.get(BASE + path, params={**filters, "page": number, "itemsPerPage": size})
    info = data["paging_info"]
    require(info["page"] == number, "GTEx returned a different page.")
    rows = [pick(item, fields) for item in data["data"][:size]]
    return records("GTEx", rows, **page_info(number*size, size, info["totalNumberOfItems"]))


def gene_id(args):
    key = args.get("gene", "")
    require(re.fullmatch(r"ENSG[0-9]{11}\.[0-9]{1,3}", key), "Get a versioned gene ID from resolve_genes.")
    return key


@api.register({"view": choice("dataset", "tissues", "samples"), "dataset": DATASET, "tissue": TISSUE,
               "sample_id": string("Optional public GTEx sample ID."), **PAGE}, ["view"])
def browse_catalog(args):
    """Read GTEx release information, tissue identifiers or public sample metadata. Sample results omit subject IDs and pathology notes."""
    view = args["view"]
    dataset = args.get("dataset", "gtex_v10")
    require(view == "samples" or not ({"tissue", "sample_id"} & args.keys()), "Use tissue and sample_id with samples.")
    if view == "dataset":
        data = client.get(BASE+"metadata/dataset", params={"datasetId": dataset})
        return records("GTEx", [pick(row, "datasetId displayName gencodeVersion genomeBuild tissueCount "
                                    "subjectCount rnaSeqSampleCount eqtlSubjectCount eqtlTissuesCount")
                               for row in data if row["datasetId"] == dataset])
    if view == "tissues":
        return fetch("dataset/tissueSiteDetail", args, "tissueSiteDetailId datasetId tissueSite tissueSiteDetail "
                     "ontologyId hasEGenes eGeneCount expressedGeneCount", datasetId=dataset)
    return fetch("dataset/sample", args, "datasetId sampleId tissueSiteDetailId dataType freezeType rin uberonId",
                 datasetId=dataset, sampleId=args.get("sample_id"), tissueSiteDetailId=args.get("tissue"))


@api.register({"query": string("Gene symbol or Ensembl gene ID, e.g. MB."), "dataset": DATASET, **PAGE}, ["query"])
def resolve_genes(args):
    """Resolve a symbol or gene ID to the correct GENCODE version for the selected GTEx release."""
    version = "v39" if args.get("dataset", "gtex_v10") == "gtex_v10" else "v26"
    return fetch("reference/gene", args, "gencodeId geneSymbol entrezGeneId gencodeVersion genomeBuild "
                 "chromosome start end geneType description", geneId=args["query"],
                 gencodeVersion=version, genomeBuild="GRCh38/hg38")


@api.register({"view": choice("medians", "summary", "values", "top"), "dataset": DATASET, "gene": GENE,
               "tissue": TISSUE, **PAGE}, ["view"])
def tissue_expression(args):
    """Find tissue medians, summary statistics, anonymous expression values for one gene and tissue, or the top expressed genes in a tissue. Values page across observations."""
    view, site = args["view"], args.get("tissue")
    dataset = args.get("dataset", "gtex_v10")
    columns = "tissueSiteDetailId datasetId gencodeId geneSymbol median unit"
    if view == "top":
        require(site and "gene" not in args, "Select a tissue without a gene.")
        return fetch("expression/topExpressedGene", args, columns, datasetId=dataset, tissueSiteDetailId=site)
    params = {"datasetId": dataset, "tissueSiteDetailId": site, "gencodeId": gene_id(args)}
    if view == "medians":
        return fetch("expression/medianGeneExpression", args, columns, **params)
    if view == "values":
        from literature_mcp import page
        require(site, "Select a tissue for expression values.")
        data = client.get(BASE+"expression/geneExpression", params={**params, "itemsPerPage": 1})
        if not data["data"]:
            return records("GTEx", [])
        row = data["data"][0]
        require(row["gencodeId"] == params["gencodeId"] and row["tissueSiteDetailId"] == site,
                "GTEx returned a different gene or tissue.")
        return page("GTEx", row["data"], args, **pick(row, columns))
    result = fetch("expression/geneExpression", args, columns + " data", **params)
    for record in result["records"]:
        values = [x for x in record.pop("data") if x is not None]
        record["observations"] = len(values)
        if values:
            record.update(mean=fmean(values), median=median(values), minimum=min(values), maximum=max(values))
    return result


@api.register({"view": choice("egenes", "single_tissue", "multi_tissue", "calculate"),
               "dataset": DATASET, "gene": GENE, "variant": VARIANT, "tissue": TISSUE, **PAGE}, ["view"])
def expression_associations(args):
    """Look up eGenes, single-tissue associations, v8 multi-tissue meta-analysis or a single GTEx dynamic eQTL calculation. Returns summary statistics only."""
    view, site, variant = args["view"], args.get("tissue"), args.get("variant")
    dataset = args.get("dataset", "gtex_v8" if view == "multi_tissue" else "gtex_v10")
    fields = "gencodeId tissueSiteDetailId datasetId geneSymbol variantId snpId nes pValue"
    if view == "egenes":
        require(site and not ({"gene", "variant"} & args.keys()), "Specify a tissue only for eGenes.")
        return fetch("association/egene", args, fields+" empiricalPValue qValue", datasetId=dataset, tissueSiteDetailId=site)
    params = {"datasetId": dataset, "variantId": variant}
    if view == "single_tissue":
        require(site and (variant or args.get("gene")), "Specify a tissue and a variant or gene.")
        return fetch("association/singleTissueEqtl", args, fields, **params, tissueSiteDetailId=site,
                     gencodeId=gene_id(args) if "gene" in args else None)
    params["gencodeId"] = gene_id(args)
    if view == "multi_tissue":
        require(dataset == "gtex_v8" and not site, "The cross-tissue meta-analysis uses v8 and all tissues.")
        return fetch("association/metasoft", args, fields+" metaP tissues", **params)
    require(site and variant and "cursor" not in args, "Specify one tissue, gene and variant without cursor.")
    data = client.get(BASE+"association/dyneqtl", params={**params, "tissueSiteDetailId": site})
    require(data.get("variantId") == variant and data.get("gencodeId") == params["gencodeId"]
            and data.get("tissueSiteDetailId") == site, "No matching GTEx calculation.")
    return records("GTEx", [pick(data, fields+" error maf tStatistic pValueThreshold")], dataset=dataset)


TOOLS = api.tools
invoke = api.invoke

if __name__ == "__main__":
    serve("expression", TOOLS, invoke, "0.1.0")
