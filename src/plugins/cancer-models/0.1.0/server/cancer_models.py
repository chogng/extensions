#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import re
from collections import Counter
from urllib.parse import quote
from literature_mcp import (Catalog, Client, PAGE, choice, clean, page, pick, records, require, serve, string)

api = Catalog()
portal = Client("www.cbioportal.org", interval=0.4, timeout=30, max_bytes=10*1024*1024)
SOURCE = "cBioPortal"
STUDY = string("Study ID from list_studies, e.g. brca_tcga.")


def study_id(args):
    key = args["study_id"]
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", key), "Invalid study ID.")
    return key


def study_info(item):
    row = pick(item, "studyId name cancerTypeId allSampleCount sequencedSampleCount cnaSampleCount referenceGenome pmid")
    row["description"] = clean(re.sub(r"<[^>]*>", " ", item.get("description") or ""), 900)
    return row


@api.register({"query": string("Optional substring of study ID, title or cancer type."), **PAGE})
def list_studies(args):
    """Browse public cancer studies by ID, title or cancer type. Sample counts are study totals."""
    term = args.get("query", "").casefold()
    data = portal.get("/api/studies", params={"projection": "SUMMARY"})
    rows = [study_info(v) for v in data if v.get("publicStudy")
            and any(term in v.get(k, "").casefold() for k in ("studyId", "name", "cancerTypeId"))]
    return page(SOURCE, rows, args)


@api.register({"study_id": STUDY, "view": choice("study", "clinical_attributes", "profiles"), **PAGE}, ["study_id"])
def get_study(args):
    """Inspect a study, molecular profiles or definitions of available clinical attributes. Returns no participant records."""
    key, view = study_id(args), args.get("view", "study")
    base = "/api/studies/" + key
    if view == "study":
        item = portal.get(base)
        require(item["studyId"] == key and item["publicStudy"], "Expected a public study.")
        return records(SOURCE, [study_info(item)])
    if view == "clinical_attributes":
        path, fields = "/clinical-attributes", "clinicalAttributeId displayName description datatype patientAttribute"
    else:
        path, fields = "/molecular-profiles", "molecularProfileId name datatype molecularAlterationType"
    return page(SOURCE, [pick(v, fields) for v in portal.get(base + path)], args, study_id=key)


def profile_and_cohort(study, copy_number):
    base = "/api/studies/" + study
    profiles = portal.get(base + "/molecular-profiles")
    kind = "COPY_NUMBER_ALTERATION" if copy_number else "MUTATION_EXTENDED"
    category = "all_cases_with_cna_data" if copy_number else "all_cases_with_mutation_data"
    matches = [v["molecularProfileId"] for v in profiles if v["molecularAlterationType"] == kind
               and (not copy_number or v["datatype"] == "DISCRETE") and not v.get("patientLevel")]
    require(len(matches) == 1, "The study needs one matching sample-level profile. Check get_study with profiles.")
    lists = portal.get(base + "/sample-lists")
    keys = [v["sampleListId"] for v in lists if v.get("category") == category and v["studyId"] == study]
    require(len(keys) == 1, "No unique profiled sample list for this study and measurement.")
    for key in (keys[0], matches[0]):
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,180}", key), "Invalid study resource.")
    return matches[0], keys[0]


@api.register({"study_id": STUDY, "gene": string("Human gene symbol or numeric Entrez gene ID, e.g. TP53.", 40),
               "view": choice("mutations", "frequency", "copy_number"), **PAGE}, ["study_id", "gene", "view"])
def gene_alterations(args):
    """Summarize recurring mutations, observed mutation frequency or discrete copy numbers for a gene. Frequencies use the study's profiled sample list, which can include samples without coverage of this gene."""
    key, gene, view = study_id(args), args["gene"].upper(), args["view"]
    require(re.fullmatch(r"[A-Z0-9][A-Z0-9.-]{0,39}", gene), "Expected a symbol or Entrez gene ID.")
    gene_id = int(gene) if gene.isdecimal() else portal.get("/api/genes/" + quote(gene, safe=""))["entrezGeneId"]
    require(0 < gene_id < 2**31, "Invalid Entrez gene ID.")
    cna = view == "copy_number"
    profile, cohort = profile_and_cohort(key, cna)
    params = {"sampleListId": cohort, "entrezGeneId": gene_id, "projection": "SUMMARY"}
    if cna:
        params["discreteCopyNumberEventType"] = "ALL"
    path = "discrete-copy-number" if cna else "mutations"
    events = portal.get(f"/api/molecular-profiles/{profile}/{path}", params=params)
    require(all(v["entrezGeneId"] == gene_id and v["studyId"] == key for v in events), "Unexpected study or gene.")
    info = {"study_id": key, "entrez_gene_id": gene_id, "profile": profile, "cohort": cohort}
    if cna:
        counts = Counter(v["alteration"] for v in events)
        labels = {-2: "deep deletion", -1: "shallow deletion", 0: "diploid", 1: "gain", 2: "amplification"}
        rows = [{"code": code, "label": labels.get(code, "other"), "samples": count}
                for code, count in sorted(counts.items())]
        return page(SOURCE, rows, args, **info)
    if view == "frequency":
        samples = portal.get("/api/sample-lists/" + cohort, params={"projection": "SUMMARY"})
        total = samples["sampleCount"]
        observed = len({v["sampleId"] for v in events})
        require(samples["studyId"] == key and 0 < total and observed <= total, "Invalid cohort size.")
        return records(SOURCE, [{"samples_with_mutation": observed, "samples_in_profiled_list": total,
                                 "fraction": observed / total}], **info)
    counts = Counter((v.get("proteinChange"), v.get("mutationType")) for v in events)
    rows = [{"protein_change": change, "type": kind, "event_count": count}
            for (change, kind), count in counts.most_common()]
    return page(SOURCE, rows, args, **info)


TOOLS = api.tools
invoke = api.invoke

if __name__ == "__main__":
    serve("cancer-models", TOOLS, invoke, "0.1.0")
