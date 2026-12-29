#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import json
import re
from urllib.parse import quote
from literature_mcp import (Catalog, Client, PAGE, SEARCH, accession, choice, clean, identifiers, integer,
                            offset, page, page_info, page_number, pick, records, require, serve, string)

api = Catalog()
pub = Client("pubchem.ncbi.nlm.nih.gov", interval=0.4, timeout=35, max_bytes=12*1024*1024)
chebi = Client("www.ebi.ac.uk", interval=0.55, timeout=30, max_bytes=6*1024*1024)
rhea = Client("sparql.rhea-db.org", interval=0.8, timeout=30)
binding = Client("bindingdb.org", interval=1.2, timeout=40, max_bytes=9*1024*1024)
PUG = "/rest/pug/compound/"
PROPERTIES = "Title,IUPACName,MolecularFormula,MolecularWeight,InChIKey,ConnectivitySMILES,XLogP,TPSA"
CHEBI = "/chebi/backend/api/public/"
CID = integer(1, 2147483647, "PubChem compound ID such as 2244.")


def properties(ids):
    if not ids:
        return []
    path = f"{PUG}cid/{','.join(map(str, ids))}/property/{PROPERTIES}/JSON"
    return pub.get(path)["PropertyTable"]["Properties"]


@api.register({"query": string("Compound name or InChIKey, or a CID for similarity.", 160),
               "mode": choice("name", "inchikey", "similarity"),
               "threshold": integer(80, 100, "Minimum two-dimensional similarity percentage, default 95."),
               **PAGE}, ["query"])
def search_compounds(args):
    """Find PubChem compounds by name, InChIKey or 2D similarity to a reference CID. Similarity is capped at the first 100 hits."""
    mode, term = args.get("mode", "name"), args["query"].strip()
    start, size = offset(args), args.get("limit", 5)
    if mode == "similarity":
        cid = accession(term, r"[1-9]\d{0,9}", "2244")
        path = PUG + "fastsimilarity_2d/cid/" + cid + "/cids/JSON"
        data = pub.get(path, params={"Threshold": args.get("threshold", 95), "MaxRecords": 100})
    else:
        require("threshold" not in args, "Use threshold only with similarity.")
        if mode == "inchikey":
            term = accession(term, r"[A-Z]{14}-[A-Z]{10}-[A-Z]", "BSYNRYMUTXBXSQ-UHFFFAOYSA-N")
        require(term not in (".", "..") and not set(term).intersection("/\\%?#"), "Use a compound name or InChIKey.")
        data = pub.get(f"{PUG}{mode}/{quote(term, safe='')}/cids/JSON")
    ids = data["IdentifierList"]["CID"]
    meta = page_info(start, size, len(ids))
    if mode == "similarity" and len(ids) == 100:
        meta["result_cap"] = 100
    return records("PubChem", properties(ids[start:start+size]), **meta)


@api.register({"cids": string("One to ten comma-separated numeric PubChem identifiers.")}, ["cids"])
def get_compounds(args):
    """Get PubChem compound names, formulas, weights, structural identifiers and computed properties."""
    ids = identifiers(args["cids"], lambda v: accession(v, r"[1-9]\d{0,9}", "2244"))
    return records("PubChem", properties(ids))


def ghs_statements(section):
    if section.get("TOCHeading") == "GHS Classification":
        for entry in section.get("Information", []):
            if entry.get("Name") in ("Signal", "GHS Hazard Statements", "Precautionary Statement Codes"):
                for value in entry.get("Value", {}).get("StringWithMarkup", []):
                    if value.get("String"):
                        yield {"field": entry["Name"], "statement": clean(value["String"], 1200),
                               "reference_number": entry.get("ReferenceNumber")}
    for part in section.get("Section", []):
        yield from ghs_statements(part)


@api.register({"cid": CID, "view": choice("assays", "safety"), **PAGE}, ["cid", "view"])
def compound_evidence(args):
    """Read PubChem assay summary rows or reported GHS hazard labels for a CID. Labels are partial and do not replace the current safety data sheet."""
    cid = args["cid"]
    if args["view"] == "assays":
        table = pub.get(f"{PUG}cid/{cid}/assaysummary/JSON")["Table"]
        columns = table["Columns"]["Column"]
        rows = [{k: clean(v, 400) for k, v in zip(columns, row["Cell"]) if v} for row in table["Row"]]
        return page("PubChem BioAssay", rows, args, cid=cid)
    item = pub.get(f"/rest/pug_view/data/compound/{cid}/JSON", params={"heading": "Safety and Hazards"})["Record"]
    statements = list(ghs_statements(item))
    return page("PubChem GHS", statements, args, cid=cid,
                link=f"https://pubchem.ncbi.nlm.nih.gov/compound/{cid}#section=Safety-and-Hazards")


@api.register(SEARCH, ["query"])
def search_chebi(args):
    """Find ChEBI entities by name or keyword and obtain their ontology IDs."""
    number, size = page_number(args, 1)
    data = chebi.get(CHEBI + "es_search/", params={"term": args["query"], "size": size, "page": number})
    rows = [pick(v["_source"], "chebi_accession name formula charge mass inchikey stars") for v in data["results"][:size]]
    return records("ChEBI", rows, **page_info((number-1)*size, size, data["total"]))


@api.register({"id": string("ChEBI ID, e.g. CHEBI:15365."), "view": choice("entity", "ontology"), **PAGE}, ["id"])
def chebi_record(args):
    """Get a ChEBI entity definition or browse its incoming and outgoing ontology relations with explicit endpoints."""
    key = accession(args["id"], r"(?:CHEBI:)?[1-9]\d{0,10}", "CHEBI:15365").split(":")[-1]
    item = chebi.get(CHEBI + "compound/" + key + "/")
    require(item.get("is_released"), "No released ChEBI entity was found.")
    if args.get("view") == "ontology":
        rows = [pick(edge, "init_id init_name relation_type final_id final_name") | {"direction": direction}
                for direction in ("outgoing", "incoming")
                for edge in item["ontology_relations"].get(direction+"_relations", [])]
        return page("ChEBI", rows, args, entity=item["chebi_accession"])
    row = pick(item, "chebi_accession name definition stars chemical_data modified_on")
    row["structure"] = pick(item.get("default_structure") or {}, "smiles standard_inchi_key")
    return records("ChEBI", [row])


def select_rhea(selection):
    query = "PREFIX rh: <http://rdf.rhea-db.org/> SELECT " + selection
    result = rhea.get("/sparql", params={"query": query, "format": "json"},
                      accept="application/sparql-results+json, application/json")
    return [{k: v["value"] for k, v in entry.items()} for entry in result["results"]["bindings"]]


@api.register({"query": string("Part of a Rhea equation, or a RHEA: accession such as RHEA:10000.", 100), **PAGE},
              ["query"])
def reactions(args):
    """Search Rhea reaction equations or resolve one reaction accession to curated metadata and references."""
    term = args["query"].strip()
    if re.fullmatch(r"(?:RHEA:)?[1-9][0-9]{3,7}", term, re.I):
        key = int(term.split(":")[-1])
        values = select_rhea(f"?field ?value WHERE {{ rh:{key} ?field ?value . }} LIMIT 250")
        if not values:
            return records("Rhea", [])
        row = {"accession": f"RHEA:{key}"}
        for item in values:
            field = item["field"].rsplit("/", 1)[-1]
            if field in ("equation", "status", "isChemicallyBalanced", "isTransport"):
                row[field] = item["value"]
            elif field in ("ec", "citation", "directionalReaction", "bidirectionalReaction"):
                row.setdefault(field, []).append(item["value"])
        return records("Rhea", [row])
    require(re.fullmatch(r"[\w .,+()/'-]{2,100}", term) and not term.lower().startswith("rhea:"),
            "Use at least two characters from an equation or a RHEA ID.")
    first, limit = offset(args), args.get("limit", 5)
    # JSON string quoting is a subset of SPARQL string literal escapes for the allowed text.
    literal = json.dumps(term.lower(), ensure_ascii=False)
    rows = select_rhea("?accession ?equation WHERE { ?r rh:equation ?equation ; rh:accession ?accession . "
                       "FILTER(CONTAINS(LCASE(STR(?equation)), " + literal + ")) } ORDER BY ?accession "
                       f"LIMIT {limit+1} OFFSET {first}")
    more = {"next_cursor": str(first + limit)} if len(rows) > limit and first + limit <= 9999 else {}
    return records("Rhea", rows[:limit], **more)


@api.register({"uniprot": string("UniProt target accession."), "smiles": string("SMILES for a compound.", 300),
               "cutoff_nm": integer(1, 10000, "Affinity cutoff in nM for a UniProt query, default 10."),
               "similarity_percent": integer(90, 100, "Similarity for a compound query, default 100."), **PAGE})
def binding_records(args):
    """Read BindingDB measurement records for a UniProt target or a compound. Supply exactly one identifier. Results depend on the selected cutoff."""
    require(("uniprot" in args) != ("smiles" in args), "Supply either uniprot or smiles.")
    params = {"response": "application/json"}
    if "uniprot" in args:
        require("similarity_percent" not in args, "Use cutoff_nm with a target.")
        key = accession(args["uniprot"], r"[A-Z0-9]{6,10}", "P00533")
        params.update(uniprot=key, cutoff=args.get("cutoff_nm", 10), code=0)
        data = binding.get("/rest/getLigandsByUniprots", params=params)
        rows = data["getLindsByUniprotsResponse"].get("affinities") or []
        output = [pick(v, "query monomerid smile affinity_type affinity pmid doi") for v in rows]
        return page("BindingDB", output, args, cutoff_nm=params["cutoff"])
    require("cutoff_nm" not in args, "Use similarity_percent with a compound.")
    require(re.fullmatch(r"[A-Za-z0-9@+()=#.\[\]*%:/\\-]+", args["smiles"]), "Expected one SMILES string.")
    params.update(smiles=args["smiles"], cutoff=args.get("similarity_percent", 100)/100)
    data = binding.get("/rest/getTargetByCompound", params=params)
    rows = data["getLindsByUniprotResponse"].get("bdb.affinities") or []
    output = [{k[4:]: v[k] for k in ("bdb.monomerid", "bdb.target", "bdb.species", "bdb.affinity_type",
                                      "bdb.affinity") if k in v} for v in rows]
    return page("BindingDB", output, args, similarity=params["cutoff"])


TOOLS = api.tools
invoke = api.invoke

if __name__ == "__main__":
    serve("chemistry", TOOLS, invoke, "0.1.0")
