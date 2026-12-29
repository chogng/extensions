#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from urllib.parse import quote
from literature_mcp import (Catalog, Client, PAGE, SEARCH, accession, choice, clean, identifiers, integer,
                            offset, page, page_info, page_number, pick, records, require, serve, string)

api = Catalog()
ebi = Client("www.ebi.ac.uk", interval=0.5, timeout=38, max_bytes=12*1024*1024)
afdb = Client("alphafold.ebi.ac.uk", interval=0.6, timeout=30, max_bytes=4*1024*1024)
EMDB = "/emdb/api/"
COMPLEX = "/intact/complex-ws/"
INTACT = "/intact/ws/"


def path_term(term):
    require(term not in (".", "..") and not set(term).intersection("/\\%?#"), "Use a keyword or accession.")
    return quote(term.strip(), safe="")


def emdb_summary(entry):
    admin = entry["admin"]
    methods = entry.get("structure_determination_list", {}).get("structure_determination", [])
    refs = entry.get("crossreferences", {}).get("pdb_list", {}).get("pdb_reference", [])
    return {"id": entry["emdb_id"], "title": clean(admin.get("title")),
            "released": admin.get("key_dates", {}).get("map_release"),
            "status": admin.get("current_status", {}).get("code", {}).get("valueOf_"),
            "methods": [m.get("method") for m in methods[:8]],
            "resolution": [rec["resolution"] for m in methods for p in m.get("image_processing", [])
                           if "resolution" in (rec := p.get("final_reconstruction", {}))][:8],
            "pdb": [r["pdb_id"] for r in refs[:40]]}


@api.register(SEARCH, ["query"])
def search_maps(args):
    """Search the EM Data Bank for microscopy entries, resolutions, release dates and linked PDB structures."""
    number, size = page_number(args, 1)
    data = ebi.get(EMDB + "search/" + path_term(args["query"]),
                   params={"rows": size, "page": number, "wt": "json"})
    start = (number - 1) * size
    more = {"next_cursor": str(start + size)} if len(data) == size and start + size <= 99999 else {}
    return records("EMDB", [emdb_summary(row) for row in data[:size]], **more)


@api.register({"ids": string("One to three comma-separated map IDs, e.g. EMD-68813."),
               "section": choice("summary", "admin", "map", "sample", "crossreferences", "structure_determination",
                                 "validation")}, ["ids"])
def map_entries(args):
    """Look up EMDB metadata by section. Validation summarizes the deposited map analysis and schema checks."""
    ids = identifiers(args["ids"], lambda v: accession(v, r"EMD-[0-9]{4,7}", "EMD-68813"), 3)
    section = args.get("section", "summary")
    rows = []
    for key in ids:
        if section == "validation":
            item = ebi.get(EMDB + "analysis/" + key)[key[4:]]
            row = pick(item, "resolution recommended_contour_level predicated_contour_level symmetry version")
            row.update(id=key, schema_check=pick(item.get("validation_json", {}), "status schema_version"))
        else:
            item = ebi.get(EMDB + "entry/" + key)
            row = emdb_summary(item)
            require(row["id"] == key, "The map identifier did not match.")
            if section == "admin":
                row["admin"] = pick(item["admin"], "current_status key_dates keywords")
            elif section == "map":
                row["map"] = pick(item.get("map", {}), "format dimensions pixel_spacing statistics size_kbytes data_type")
            elif section == "sample":
                sample = item.get("sample", {})
                parts = sample.get("macromolecule_list", {}).get("macromolecule", [])
                row["sample"] = {"name": clean((sample.get("name") or {}).get("valueOf_")), "component_count": len(parts),
                                 "components": [pick(v, "name instance_type number_of_copies") for v in parts[:24]]}
            elif section == "crossreferences":
                citation = item.get(section, {}).get("citation_list", {}).get("primary_citation", {})
                row["citation"] = pick(citation.get("citation_type", {}), "title journal year external_references")
            elif section == "structure_determination":
                methods = item.get("structure_determination_list", {}).get(section, [])
                row[section] = [pick(m, "structure_determination_id method aggregation_state") for m in methods[:12]]
        rows.append(row)
    return records("EMDB", rows, section=section)


@api.register(SEARCH, ["query"])
def search_complexes(args):
    """Find curated Complex Portal complexes by participant accession, gene or name."""
    first, size = offset(args), args.get("limit", 5)
    result = ebi.get(COMPLEX + "search/" + path_term(args["query"]),
                     params={"format": "json", "first": first, "number": size})
    rows = [pick(v, "complexAC complexName organismName predictedComplex") | {"description": clean(v.get("description"))}
            for v in result["elements"][:size]]
    return records("Complex Portal", rows, **page_info(first, size, result["totalNumberOfResults"]))


@api.register({"ids": string("One to three comma-separated Complex Portal IDs such as CPX-2158.")}, ["ids"])
def get_complexes(args):
    """Get named complexes, functions and up to 40 annotated participants per complex."""
    ids = identifiers(args["ids"], lambda v: accession(v, r"CPX-\d{1,10}", "CPX-2158"), 3)
    rows = []
    for key in ids:
        data = ebi.get(COMPLEX + "complex/" + key)
        row = pick(data, "name complexAc systematicName species evidenceType predictedComplex")
        parts = data.get("participants") or []
        row.update(function=clean(" ".join(data.get("functions") or []), 1000), participant_count=len(parts),
                   participants=[pick(v, "identifier name stochiometry bioRole") for v in parts[:40]])
        rows.append(row)
    return records("Complex Portal", rows)


@api.register({**SEARCH, "view": choice("interactions", "network", "interactors")}, ["query"])
def search_intact(args):
    """Look up IntAct interactors, interaction evidence or a network. The network includes only nodes and edges from the requested page, including repeated observations."""
    number, size = page_number(args)
    view = args.get("view", "interactions")
    params = {"page": number, "pageSize": size}
    extra = {}
    if view == "interactors":
        data = ebi.get(INTACT + "interactor/findInteractor/" + path_term(args["query"]), params=params)
        rows = [pick(v, "interactorAc interactorName interactorIntactName interactorPreferredIdentifier "
                        "interactorDescription interactorType interactorSpecies interactionCount")
                for v in data["content"][:size]]
    else:
        data = ebi.get(INTACT + "interaction/findInteractionWithFacet",
                       params={**params, "query": args["query"], "minMIScore": 0, "maxMIScore": 1}, body={})["data"]
        edges = data["content"][:size]
        rows = [pick(v, "ac acA acB uniqueIdA uniqueIdB moleculeA moleculeB detectionMethod intactMiscore "
                        "publicationPubmedIdentifier negative") for v in edges]
        if view == "network":
            nodes = {}
            for edge in edges:
                for side in "AB":
                    key = edge.get("ac" + side)
                    if key:
                        node = nodes.setdefault(key, {"accession": key})
                        for label, field in (("id", "uniqueId"), ("name", "molecule"), ("taxon", "taxId")):
                            value = edge.get(field + side)
                            if value is not None:
                                node.setdefault(label, value)
            extra["nodes"] = list(nodes.values())
            extra["edge_keys"] = ["acA", "acB"]
    return records("IntAct", rows, **extra, **page_info(number*size, size, data["totalElements"]))


@api.register({"id": string("IntAct interaction accession such as EBI-1027836.")}, ["id"])
def get_interaction(args):
    """Get an IntAct interaction, its publication, detection method, confidence and negative evidence flag."""
    key = accession(args["id"], r"EBI-\d{1,12}", "EBI-1027836")
    data = ebi.get(INTACT + "graph/interaction/details/" + key)
    row = pick(data, "interactionAc type shortLabel detectionMethod negative confidences")
    row["publication"] = pick(data.get("publication") or {}, "pubmedId title journal publicationDate")
    return records("IntAct", [row])


@api.register({"uniprot": string("A UniProt accession, e.g. P69905."),
               "start": integer(1, 1000000, "Optional first residue, one-based."),
               "end": integer(1, 1000000, "Optional last residue, inclusive. Defaults to start."), **PAGE}, ["uniprot"])
def predicted_structures(args):
    """Find AlphaFold DB model metadata and confidence summaries. Supply a residue or range to check whether a model covers the whole interval."""
    key = accession(args["uniprot"], r"[A-Z0-9]{6,10}(?:-\d{1,3})?", "P69905")
    start, end = args.get("start"), args.get("end", args.get("start"))
    require(end is None or (start and end >= start), "Use start and optional end in ascending order.")
    data = afdb.get("/api/prediction/" + key)
    rows = []
    for model in data:
        row = pick(model, "uniprotAccession gene organismScientificName modelEntityId uniprotStart uniprotEnd "
                   "modelCreatedDate latestVersion globalMetricValue fractionPlddtConfident fractionPlddtVeryHigh "
                   "cifUrl pdbUrl paeImageUrl")
        if start:
            lo, hi = model.get("uniprotStart"), model.get("uniprotEnd")
            row["covers_interval"] = lo <= start <= end <= hi if lo and hi else None
        rows.append(row)
    return page("AlphaFold DB", rows, args)


TOOLS = api.tools
invoke = api.invoke

if __name__ == "__main__":
    serve("structures-interactions", TOOLS, invoke, "0.1.0")
