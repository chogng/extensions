#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import re
from literature_mcp import (Catalog, Client, PAGE, choice, integer, offset, page, page_info, pick,
                            records, require, serve, string)

api = Catalog()
client = Client("rest.ensembl.org", interval=0.35, timeout=30, max_bytes=4*1024*1024)
SOURCE = "Ensembl REST"
GENE = string("Human gene symbol or Ensembl gene ID (ENSG).", 50)
TRANSCRIPT = string("Public human gene or transcript ID (ENSG or ENST).", 24)


def gene(value):
    symbol = require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,49}", value), "Enter a human gene symbol or ENSG ID.")[0]
    exact = re.fullmatch(r"ENSG\d{11}", symbol.upper())
    path = "/lookup/id/" + symbol.upper() if exact else "/lookup/symbol/homo_sapiens/" + symbol
    item = client.get(path)
    require(item["species"] == "homo_sapiens" and item.get("object_type") == "Gene"
            and (not exact or item["id"] == symbol.upper()), "Unexpected Ensembl gene.")
    return item


@api.register({"gene": GENE, "view": choice("gene", "references", "homology"),
               "target_species": string("Optional Ensembl species name, e.g. mus_musculus.", 64),
               **PAGE}, ["gene", "view"])
def gene_annotation(args):
    """Look up a human gene, its database cross-references or homolog identifiers in Ensembl. Homology results contain no alignments."""
    view = args["view"]
    species = args.get("target_species")
    require(not species or view == "homology", "Use target_species only for homology.")
    data = gene(args["gene"])
    key = data["id"]
    if view == "gene":
        rows = [pick(data, "id version display_name description object_type assembly_name seq_region_name start end "
                      "strand biotype canonical_transcript species")]
    elif view == "references":
        rows = [pick(x, "dbname primary_id display_id description info_type")
                for x in client.get("/xrefs/id/" + key)]
    else:
        matches = client.get("/homology/id/homo_sapiens/" + key, params={
            "target_species": species, "sequence": "none", "aligned": 0, "format": "condensed"})["data"]
        rows = [pick(x, "id protein_id species type taxonomy_level") for hit in matches if hit["id"] == key
                for x in hit["homologies"]]
    return page(SOURCE, rows, args, gene_id=key)


@api.register({"rsid": string("Public dbSNP identifier, e.g. rs334.", 18), **PAGE}, ["rsid"])
def variant_consequences(args):
    """Read Ensembl VEP annotations for a known human rsID. Predicted transcript consequences do not establish clinical significance."""
    key = require(re.fullmatch(r"rs[1-9]\d{0,14}", args["rsid"].lower()), "Expected an rsID.")[0]
    data = client.get("/vep/human/id/" + key)
    match = next((item for item in data if item.get("input") == key), None)
    require(match, "Unknown variant.")
    rows = [pick(v, "gene_id gene_symbol transcript_id biotype consequence_terms impact canonical")
            for v in match.get("transcript_consequences", [])]
    return page(SOURCE, rows, args, variant=pick(match, "id start end assembly_name seq_region_name most_severe_consequence"))


@api.register({"region": string("GRCh38 coordinates, e.g. 11:5225460-5225500. Up to 100 kb."),
               "feature": choice("gene", "transcript", "exon", "variation"), **PAGE}, ["region", "feature"])
def region_features(args):
    """Find annotated genes, transcripts, exons or known variants overlapping a human reference interval."""
    region = require(re.fullmatch(r"([1-9]|1\d|2[0-2]|X|Y|MT):([1-9]\d{0,8})-([1-9]\d{0,8})", args["region"]),
                     "Expected a GRCh38 chromosome interval.")
    require(0 <= int(region[3]) - int(region[2]) < 100000, "Choose an interval of at most 100 kb.")
    items = client.get("/overlap/region/human/" + region[0], params={"feature": args["feature"]})
    fields = "id gene_id external_name biotype feature_type start end seq_region_name strand assembly_name description"
    return page(SOURCE, [pick(r, fields) for r in items], args, region=region[0])


@api.register({"identifier": TRANSCRIPT, "type": choice("genomic", "cdna", "cds"),
               "length": integer(1, 1000, "Number of reference bases, default 200."), "cursor": PAGE["cursor"]},
              ["identifier"])
def reference_sequence(args):
    """Read a bounded page of a published human Ensembl reference sequence by stable ID. Use a transcript for cDNA or CDS. Offsets are zero-based within the returned reference."""
    key = require(re.fullmatch(r"ENS[GT][0-9]{11}", args["identifier"].upper()), "Use a human ENSG or ENST ID.")[0]
    kind = args.get("type", "genomic")
    require(kind == "genomic" or key.startswith("ENST"), "Use an ENST transcript for cDNA or CDS.")
    start, size = offset(args, 4000000), args.get("length", 200)
    item = client.get("/sequence/id/" + key, params={"type": kind})
    require(isinstance(item, dict) and item["id"] == key, "Different reference returned.")
    seq = item["seq"]
    require(start < len(seq), "Cursor beyond this reference.")
    return records(SOURCE, [{**pick(item, "id version molecule"), "type": kind, "offset": start,
                    "sequence": seq[start:start+size]}], **page_info(start, size, len(seq), maximum=4000000))


TOOLS = api.tools
invoke = api.invoke

if __name__ == "__main__":
    serve("genomes", TOOLS, invoke, "0.1.0")
