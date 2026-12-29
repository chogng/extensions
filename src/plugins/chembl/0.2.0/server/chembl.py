#!/usr/bin/env python3
import sys
from pathlib import Path
from urllib.parse import urlencode

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from literature_mcp import Catalog, PAGE, choice, string, records, pick, require
from literature_mcp import Client, SEARCH, accession, clean, offset, page_info, serve, tool

client = Client("www.ebi.ac.uk", interval=0.25, timeout=48)
FIELDS = "molecule_chembl_id,pref_name,molecule_type,max_phase,first_approval"
BASE = "/chembl/api/data/molecule/"
TOOLS = [
    tool("search_compounds", "Search public ChEMBL molecule records by name or synonym and get ChEMBL IDs.",
         SEARCH, ["query"]),
    tool("get_compound", "Look up one ChEMBL molecule by its CHEMBL identifier, including synonyms and "
         "reported properties and recorded development phase. Phase alone does not establish a current approval.",
         {"chembl_id": {"type": "string", "maxLength": 18}}, ["chembl_id"]),
]


def chembl_id(value):
    return accession(value, r"CHEMBL[1-9][0-9]{0,11}", "CHEMBL25")


def record(item, expected=None):
    key = chembl_id(item["molecule_chembl_id"])
    if expected and expected != key:
        raise ValueError("ChEMBL returned a different molecule.")
    row = {"chembl_id": key, "title": clean(item.get("pref_name")) or key,
           "url": "https://www.ebi.ac.uk/chembl/explore/compound/" + key,
           "molecule_type": clean(item.get("molecule_type")), "max_phase": item.get("max_phase"),
           "first_approval_year": item.get("first_approval")}
    if expected:
        names = {}
        for entry in item.get("molecule_synonyms") or []:
            name = clean(entry.get("molecule_synonym") or entry.get("synonyms"), 150)
            if name and name.casefold() != row["title"].casefold():
                names.setdefault(name.casefold(), name)
        row.update(properties=pick(item.get("molecule_properties") or {}, "alogp psa full_mwt hba hbd rtb"),
                   synonyms=list(names.values())[:20], synonyms_truncated=len(names) > 20)
    return row


def base_invoke(name, args):
    if name == "get_compound":
        key = chembl_id(args["chembl_id"])
        path = BASE + key + ".json?" + urlencode({"only": FIELDS + ",molecule_synonyms,molecule_properties"})
        return {"source": "ChEMBL", "records": [record(client.get(path), key)]}
    limit = args.get("limit", 5)
    start = offset(args)
    query = urlencode({"q": args["query"], "limit": limit, "offset": start, "only": FIELDS})
    data = client.get(BASE + "search.json?" + query)
    return {"source": "ChEMBL", "records": [record(item) for item in data["molecules"][:limit]],
            **page_info(start, limit, data["page_meta"]["total_count"])}


api = Catalog()

CHEMBL_ID = string("ChEMBL compound ID, for example CHEMBL25.", 18)


def browse(endpoint, field, filters, args, selection, primary):
    start, size = offset(args), args.get("limit", 5)
    # The drug resource cannot serialize every field projection. Select the output locally.
    data = client.get("/chembl/api/data/" + endpoint + ".json", params={
        **filters, "limit": size, "offset": start, "only": None if endpoint == "drug" else selection.replace(" ", ",")})
    output = []
    for item in data[field][:size]:
        row = pick(item, selection)
        require(row.get(primary) is not None, "Missing ChEMBL record identifier.")
        for key in ("molecule_chembl_id", "target_chembl_id"):
            if key in filters and row.get(key) != filters[key]:
                raise ValueError("ChEMBL returned a different identifier.")
        output.append(row)
    return records("ChEMBL", output, **page_info(start, size, data["page_meta"]["total_count"]))


@api.register(SEARCH, ["query"])
def search_drugs(args):
    """Search ChEMBL drug names. Report recorded phases, routes and withdrawal flags, not clinical advice."""
    return browse("drug", "drugs", {"pref_name__icontains": args["query"]}, args,
                  "molecule_chembl_id pref_name drug_type first_approval max_phase withdrawn_flag "
                  "oral parenteral topical black_box_warning", "molecule_chembl_id")


@api.register(SEARCH, ["query"])
def search_targets(args):
    """Search ChEMBL targets by name. Returns identifiers, type and organism for each record."""
    return browse("target/search", "targets", {"q": args["query"]}, args,
                  "target_chembl_id pref_name target_type organism tax_id", "target_chembl_id")


@api.register({"chembl_id": CHEMBL_ID, "view": choice("activities", "mechanisms", "admet"), **PAGE},
              ["chembl_id", "view"])
def get_compound_evidence(args):
    """Read assay measurements, mechanism annotations or reported ADMET assay results. ADMET is assay type A. Values are observations, not predictions or dosing guidance."""
    key = chembl_id(args["chembl_id"])
    filters = {"molecule_chembl_id": key}
    if args["view"] == "mechanisms":
        return browse("mechanism", "mechanisms", filters, args,
                      "mec_id molecule_chembl_id target_chembl_id mechanism_of_action action_type direct_interaction "
                      "disease_efficacy molecular_mechanism", "mec_id")
    if args["view"] == "admet":
        filters["assay_type"] = "A"
    return browse("activity", "activities", filters, args,
                  "activity_id assay_chembl_id assay_type molecule_chembl_id target_chembl_id document_chembl_id "
                  "standard_relation standard_type standard_value standard_units data_validity_comment", "activity_id")



base_tools = frozenset(spec["name"] for spec in TOOLS)
TOOLS.extend(api.tools)


def invoke(name, args):
    if name in base_tools:
        return base_invoke(name, args)
    return api.invoke(name, args)


if __name__ == "__main__":
    serve("chembl", TOOLS, invoke, "0.2.0")
