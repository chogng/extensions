#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import csv
import io
import re
from urllib.parse import urlsplit
from literature_mcp import (Catalog, Client, NotFound, PAGE, SEARCH, TransportError, accession, choice, clean, identifiers, page,
                            page_info, page_number, pick, records, require, serve, string)

api = Catalog()
ebi = Client("www.ebi.ac.uk", interval=0.55, timeout=40, max_bytes=10*1024*1024)
files = Client("ftp.ebi.ac.uk", interval=0.8, timeout=35, max_bytes=8*1024*1024)
BIO = "/biostudies/api/v1/"
METABO = "/metabolights/ws/studies"
MG = "/metagenomics/api/v1/studies"
ARRAY_ID = string("An ArrayExpress experiment accession such as E-MTAB-53.")
METABO_ID = string("A public MetaboLights accession such as MTBLS1.")


def public_array_id(value):
    return accession(value, r"E-[A-Z]{3,6}-\d{1,10}", "E-MTAB-53")


def page_result(source, rows, number, size, total):
    return records(source, rows, **page_info((number - 1)*size, size, total, maximum=99999))


@api.register(SEARCH, ["query"])
def search_experiments(args):
    """Find public ArrayExpress experiments in BioStudies. Use the accession to inspect an experiment, file list or sample table."""
    number, size = page_number(args, 1)
    data = ebi.get(BIO + "arrayexpress/search", params={"query": args["query"], "page": number, "pageSize": size})
    rows = [pick(v, "accession title files release_date") for v in data["hits"][:size] if v.get("isPublic")]
    return page_result("ArrayExpress", rows, number, size, data["totalHits"])


def array_files(section):
    # BioStudies groups repeated subsections and files in nested arrays.
    if isinstance(section, list):
        for part in section:
            yield from array_files(part)
    elif isinstance(section, dict):
        if "path" in section:
            file = pick(section, "path size type")
            for attr in section.get("attributes", []):
                if attr.get("name") == "Samples" and attr.get("value"):
                    file["samples"] = [v.strip() for v in attr["value"].split(",") if v.strip()]
            yield file
        for key in ("files", "subsections"):
            if section.get(key):
                yield from array_files(section[key])


def sample_rows(key):
    info = ebi.get(BIO + "studies/" + key + "/info")
    require(info.get("isPublic"), "Expected a public study.")
    # The BioStudies API indicates the storage backend. Always use a fixed HTTPS host.
    path = urlsplit(info.get("ftpLink", "")).path
    require(re.fullmatch(r"/biostudies/(?:fire|nfs)/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+/" + re.escape(key), path),
            "This study has no supported public sample table.")
    data = files.get(f"{path}/Files/{key}.sdrf.txt", text=True)
    reader = csv.DictReader(io.StringIO(data), delimiter="\t")
    cols = [field for field in reader.fieldnames or []
            if field.lower() in ("source name", "sample name", "material type", "array design ref")
            or re.fullmatch(r"characteristics\s*\[(organism|organism part|cell type|tissue|strainorline)\]", field, re.I)]
    require(cols, "No sample columns found in this SDRF table.")
    seen = set()
    rows = []
    for item in reader:
        row = {k: clean(item[k], 200) for k in cols if item.get(k)}
        token = tuple(row.items())
        if row and token not in seen:
            seen.add(token)
            rows.append(row)
    return rows


@api.register({"id": ARRAY_ID, "view": choice("experiment", "files", "samples"), **PAGE}, ["id"])
def get_experiment(args):
    """Read experiment metadata, file entries or distinct sample labels with selected public characteristics from the SDRF."""
    key = public_array_id(args["id"])
    view = args.get("view", "experiment")
    if view == "samples":
        try:
            rows = sample_rows(key)
            if rows:
                return page("ArrayExpress", rows, args, experiment=key, table="SDRF")
        except (TransportError, NotFound):
            # Some studies expose sample links only in the BioStudies file index.
            pass
    item = ebi.get(BIO + "studies/" + key)
    require(item["accno"] == key, "Unexpected BioStudies accession.")
    section = item["section"]
    if view == "samples":
        names = dict.fromkeys(label for f in array_files(section) for label in f.get("samples", []))
        require(names, "No sample table or sample labels were available.")
        return page("ArrayExpress", [{"Sample Name": name} for name in names], args, experiment=key,
                    table="BioStudies file index", note="Only file-linked sample labels are available. SDRF unavailable.")
    if view == "files":
        rows = [pick(v, "path size type") for v in array_files(section)]
        return page("ArrayExpress", rows, args, experiment=key)
    row = {"accession": key}
    for attr in section["attributes"]:
        prop = attr["name"]
        if prop in ("Title", "Description", "Study type", "Organism", "Study Design"):
            row.setdefault(prop, []).append(clean(attr.get("value"), 1500))
    return records("ArrayExpress", [row])


def metabolights_id(value):
    return accession(value, r"MTBLS\d{1,10}", "MTBLS1")


@api.register(PAGE)
def list_metabolights(args):
    """List published MetaboLights study accessions for use with get_metabolights or metabolights_files."""
    data = ebi.get(METABO)["content"]
    return page("MetaboLights", [{"accession": v} for v in data], args)


@api.register({"ids": string("One to three comma-separated public study IDs, e.g. MTBLS1.")}, ["ids"])
def get_metabolights(args):
    """Get descriptions, release status and organisms for public metabolomics studies."""
    rows = []
    for key in identifiers(args["ids"], metabolights_id, 3):
        item = ebi.get(METABO + "/public/study/" + key)["content"]
        require(item and item["publicStudy"] and item["studyIdentifier"] == key, "No matching public study.")
        row = pick(item, "studyIdentifier title studyStatus studyPublicReleaseDate revisionNumber studySize")
        row["description"] = clean(item.get("studyDescription") or item.get("description"), 1400)
        row["organisms"] = [pick(v, "organismName organismPart") for v in item.get("organism", [])[:30]]
        rows.append(row)
    return records("MetaboLights", rows)


@api.register({"id": METABO_ID, "view": choice("metadata", "data"),
               "contains": string("Optional case-insensitive substring of the file name."), **PAGE}, ["id"])
def metabolights_files(args):
    """List study metadata files or search the public data file index for an individual MetaboLights study."""
    key, term = metabolights_id(args["id"]), args.get("contains", "").casefold()
    if args.get("view") == "data":
        data = ebi.get(f"{METABO}/{key}/public-data-files", params={"file_match": "true"})
        rows = [pick(row, "name size") for row in data["files"] if term in row["name"].casefold()]
    else:
        data = ebi.get(f"{METABO}/{key}/files")
        rows = [pick(row, "file type createdAt") for row in data["study"] if term in row["file"].casefold()]
    return page("MetaboLights", rows, args, study=key)


def mg_id(value):
    return accession(value, r"MGYS\d{8}", "MGYS00006821")


def mg_study(data):
    attrs = data["attributes"]
    require(not attrs.get("is-private"), "Expected a public study.")
    return pick(attrs, "accession study-name secondary-accession bioproject samples-count public-release-date "
                "last-update centre-name") | {"abstract": clean(attrs.get("study-abstract"), 1200)}


@api.register(SEARCH, ["query"])
def search_mgnify(args):
    """Search public MGnify metagenomics study titles and summaries."""
    number, size = page_number(args, 1)
    data = ebi.get(MG, params={"search": args["query"], "page": number, "page_size": size})
    return page_result("MGnify", [mg_study(v) for v in data["data"][:size]], number, size,
                       data["meta"]["pagination"]["count"])


@api.register({"ids": string("One to three MGYS IDs or a single study for analyses."),
               "view": choice("studies", "analyses"), **PAGE}, ["ids"])
def get_mgnify(args):
    """Read MGnify study records or page through published analysis accessions, dates and status for one study."""
    if args.get("view") == "analyses":
        key = mg_id(args["ids"])
        number, size = page_number(args, 1)
        data = ebi.get(f"{MG}/{key}/analyses", params={"page": number, "page_size": size})
        rows = [pick(v["attributes"], "accession experiment-type pipeline-version analysis-status complete-time")
                for v in data["data"][:size] if not v["attributes"].get("is-private")]
        return page_result("MGnify", rows, number, size, data["meta"]["pagination"]["count"])
    keys = identifiers(args["ids"], mg_id, 3)
    return records("MGnify", [mg_study(ebi.get(f"{MG}/{key}")["data"]) for key in keys])


TOOLS = api.tools
invoke = api.invoke

if __name__ == "__main__":
    serve("omics-archives", TOOLS, invoke, "0.1.0")
