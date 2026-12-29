#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import re
from xml.etree import ElementTree as ET
from literature_mcp import Catalog, Client, PAGE, clean, choice, identifiers, page, require, serve, string

# The unversioned BioMart URL redirects to this release. Pin the host and schema together.
client = Client("jun2026.archive.ensembl.org", interval=0.6, timeout=42, max_bytes=5 * 1024 * 1024)
api = Catalog()
PATH = "/biomart/martservice"
SOURCE = "Ensembl BioMart 116"
DATASET = string("A dataset name from the catalog. Default hsapiens_gene_ensembl.", 100)
HUMAN = "hsapiens_gene_ensembl"
COMMON = ("ensembl_gene_id", "ensembl_transcript_id", "ensembl_peptide_id", "external_gene_name",
          "chromosome_name", "start_position", "end_position", "gene_biotype", "description", "entrezgene_id",
          "hgnc_symbol", "hgnc_id", "uniprotswissprot", "refseq_mrna", "go_id")


def token(value):
    require(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,99}", value), "Use a catalog field name.")
    return value


@api.register({"view": choice("marts", "datasets", "common_attributes", "attributes", "filters"),
               "mart": string("Mart name for listing datasets. Default ENSEMBL_MART_ENSEMBL.", 90),
               "dataset": DATASET, "contains": string("Optional substring of a name or label."), **PAGE}, ["view"])
def browse_catalog(args):
    """Explore Ensembl marts, datasets, standard or all attributes and filters. Use the returned machine names in query_annotations."""
    view = args["view"]
    require("dataset" not in args or view not in ("marts", "datasets"), "Use dataset for attributes or filters.")
    require("mart" not in args or view == "datasets", "Use mart for the dataset list.")
    if view == "marts":
        tree = client.get(PATH, params={"type": "registry"}, xml=True)
        rows = [{"name": item.get("name"), "label": item.get("displayName")} for item in tree if item.get("name")]
    else:
        if view == "datasets":
            params = {"type": view, "mart": token(args.get("mart", "ENSEMBL_MART_ENSEMBL"))}
        else:
            params = {"type": "filters" if view == "filters" else "attributes",
                      "dataset": token(args.get("dataset", HUMAN))}
        result = client.get(PATH, params=params, text=True)
        check(result)
        rows = []
        for line in result.splitlines():
            fields = line.strip().split("\t")
            idx = 1 if view == "datasets" else 0
            if len(fields) <= idx + 1 or not fields[idx]:
                continue
            if view == "common_attributes" and fields[0] not in COMMON:
                continue
            row = {"name": fields[idx], "label": clean(fields[idx+1])}
            if len(fields) > 3 and not idx:
                row["page"] = fields[3]
            if view == "attributes" and len(fields) > 2:
                row["description"] = clean(fields[2])
            rows.append(row)
    term = args.get("contains", "").casefold()
    return page(SOURCE, [r for r in rows if term in (r["name"]+" "+r["label"]).casefold()], args)


def check(value):
    if value.lstrip().lower().startswith(("query error", "error", "biomart::", "martservice exception", "<")):
        raise ValueError("BioMart rejected the fields. Check that the filter and attributes share the dataset.")


@api.register({"dataset": DATASET, "filter": string("A filter name such as hgnc_symbol or ensembl_gene_id."),
               "values": string("One to 50 comma-separated gene symbols or other public identifiers.", 1000),
               "attributes": string("One to 12 annotation names, comma-separated. Include the source ID for mapping.", 600),
               **PAGE}, ["filter", "values", "attributes"])
def query_annotations(args):
    """Retrieve annotations or translate single and batch identifiers in a filtered TSV query. Use annotation columns, not sequence downloads."""
    columns = identifiers(args["attributes"], token, 12)
    require(not any(re.search(r"(^|_)(?:sequence|peptide|cdna|coding|utr|flank|transcript_exon_intron)($|_)", c)
                    and c != "ensembl_peptide_id" for c in columns), "Select annotation fields.")
    def identifier(value):
        require(re.fullmatch(r"[A-Za-z0-9_.:+-]{1,90}", value), "Enter public gene or feature identifiers.")
        return value
    values = identifiers(args["values"], identifier, 50)
    query = ET.Element("Query", virtualSchemaName="default", formatter="TSV", header="0",
                       uniqueRows="1", datasetConfigVersion="0.6")
    dataset = ET.SubElement(query, "Dataset", name=token(args.get("dataset", HUMAN)), interface="default")
    ET.SubElement(dataset, "Filter", name=token(args["filter"]), value=",".join(values))
    for name in columns:
        ET.SubElement(dataset, "Attribute", name=name)
    data = client.get(PATH, params={"query": ET.tostring(query, encoding="unicode")}, text=True)
    check(data)
    rows = []
    for line in data.splitlines():
        if not line:
            continue
        fields = line.split("\t")
        require(len(fields) == len(columns), "BioMart returned an unexpected field count.")
        rows.append(dict(zip(columns, (clean(v, 600) for v in fields))))
    return page(SOURCE, rows, args, dataset=dataset.get("name"))


TOOLS = api.tools
invoke = api.invoke

if __name__ == "__main__":
    serve("biomart", TOOLS, invoke, "0.1.0")
