#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import json
import re
from literature_mcp import (Catalog, Client, PAGE, accession, choice, clean, integer, page, page_info, page_number,
                            pick, records, require, serve, string)

api = Catalog()
clingen = Client("search.clinicalgenome.org", use_certifi=True, interval=1, timeout=35, max_bytes=8*1024*1024)
actionability = Client("actionability.clinicalgenome.org", interval=1, timeout=35, max_bytes=5*1024*1024)
erepo = Client("erepo.genome.network", interval=1, timeout=35, max_bytes=10*1024*1024)
civic = Client("civicdb.org", interval=0.6, timeout=32)
targets = Client("api.platform.opentargets.org", interval=0.6, timeout=35, max_bytes=6*1024*1024)
OT = "/api/v4/graphql"
GENE = string("Gene symbol such as BRCA1.", 40)


def gene_symbol(value):
    return accession(value, r"[A-Z0-9][A-Z0-9.-]{0,39}", "BRCA1")


@api.register({"gene": GENE, "view": choice("validity", "dosage", "adult", "pediatric"), **PAGE}, ["gene", "view"])
def clingen_gene(args):
    """Retrieve ClinGen gene-disease validity, dosage assertions or adult and pediatric actionability report metadata. Use the date and linked report to check currency. Not medical advice."""
    gene, view = gene_symbol(args["gene"]), args["view"]
    if view in ("adult", "pediatric"):
        data = actionability.get(f"/ac/{view.capitalize()}/api/summ", params={"flavor": "flat"})
        rows = {}
        for values in data["rows"]:
            item = dict(zip(data["columns"], values))
            if gene in {s.strip().upper() for s in (item.get("geneOrVariant") or "").split(",")}:
                key = (item["docId"], item.get("disease"))
                rows[key] = pick(item, "docId context contextIri release releaseDate geneOrVariant disease status-overall")
        return page("ClinGen Actionability", list(rows.values()), args, report_context=view)
    data = clingen.get("/api/" + view)
    fields = ("symbol hgnc_id disease_name mondo moi classification ep report_id date" if view == "validity" else
              "symbol hgnc_id grch38 haplo_assertion triplo_assertion haplo_disease triplo_disease date")
    rows = [pick(v, fields) for v in data["rows"] if (v.get("symbol") or "").upper() == gene]
    return page("ClinGen", rows, args, curation=view)


@api.register({"identifier": string("ClinGen allele ID (CA...) or gene symbol.", 40), **PAGE}, ["identifier"])
def clingen_classifications(args):
    """List released ClinGen Evidence Repository classifications with conditions, panel attribution and dates. Preserve differing panel interpretations."""
    key = gene_symbol(args["identifier"])
    param = "caid" if re.fullmatch(r"CA\d+", key) else "gene"
    data = erepo.get("/evrepo/api/classifications", params={param: key, "matchMode": "exact", "matchLimit": "none"})
    rows = []
    for item in data["variantInterpretations"]:
        row = pick(item, "@id caid variationId publishedDate")
        row["gene"] = (item.get("gene") or {}).get("label")
        row["condition"] = (item.get("condition") or {}).get("label")
        row["assertions"] = [{"guideline": rule.get("label"), "panel": agent.get("affiliation"),
                              "classification": (agent.get("outcome") or {}).get("label")}
                             for rule in item.get("guidelines") or [] for agent in rule.get("agents") or []][:12]
        rows.append(row)
    return page("ClinGen Evidence Repository", rows, args)


# Operation name, filter, selected fields. Only the bound variables carry user input.
CIVIC = {
    "genes": ("genes", "entrezSymbols", "entrezId"),
    "variants": ("variants", "name", "variantAliases"),
    "evidence": ("evidenceItems", "diseaseName", "significance evidenceLevel evidenceType status flagged "
                 "molecularProfile{id name} disease{id name} therapies{id name}"),
    "assertions": ("assertions", "diseaseName", "significance assertionType status flagged molecularProfile{id name} disease{id name}"),
    "profiles": ("molecularProfiles", "name", "molecularProfileScore deprecated"),
    "diseases": ("diseases", "name", "doid"),
    "therapies": ("therapies", "name", "ncitId"),
}
SINGLE = {"variants": ("variant", ""), "evidence": ("evidenceItem", "description"),
          "assertions": ("assertion", "summary"), "profiles": ("molecularProfile", "description")}
CIVIC_ID = integer(1, 2147483647, "Numeric CIViC ID from search_civic.")


@api.register({"kind": choice(*CIVIC),
               "query": string("Gene symbol for genes, disease name for evidence or assertions, otherwise a name.", 140),
               "gene_id": CIVIC_ID, "variant_id": CIVIC_ID, **PAGE}, ["kind"])
def search_civic(args):
    """Search CIViC genes, variants, molecular profiles, diseases, therapies, evidence and assertions. Use gene_id for variants or profiles, variant_id for evidence or assertions. Review status and flags before interpretation."""
    kind, after = args["kind"], args.get("cursor")
    require(not after or re.fullmatch(r"[-A-Za-z0-9_+/=]{1,512}", after), "Invalid CIViC cursor.")
    operation, arg, fields = CIVIC[kind]
    require(sum(k in args for k in ("query", "gene_id", "variant_id")) == 1,
            "Supply exactly one query, gene_id or variant_id.")
    if "gene_id" in args:
        require(kind in ("variants", "profiles"), "Use gene_id with variants or profiles.")
        arg, dtype, value = "geneId", "Int!", args["gene_id"]
    elif "variant_id" in args:
        require(kind in ("evidence", "assertions"), "Use variant_id with evidence or assertions.")
        arg, dtype, value = "variantId", "Int!", args["variant_id"]
    elif kind == "genes":
        dtype, value = "[String!]!", [gene_symbol(args["query"])]
    else:
        dtype, value = "String!", args["query"]
    document = ("query Find($q:" + dtype + ",$size:Int!,$after:String){result:" + operation + "(" + arg +
                ":$q,first:$size,after:$after){nodes{id name link " + fields + "} pageInfo{hasNextPage endCursor}}}")
    data = civic.graphql("/api/graphql", document, q=value, size=args.get("limit", 5), after=after)["result"]
    info = data["pageInfo"]
    return records("CIViC", data["nodes"], **({"next_cursor": info["endCursor"]} if info["hasNextPage"] else {}))


@api.register({"kind": choice(*SINGLE), "id": CIVIC_ID}, ["kind", "id"])
def civic_record(args):
    """Read an individual CIViC variant, evidence item, assertion or molecular profile by its numeric ID."""
    operation, extra = SINGLE[args["kind"]]
    fields = CIVIC[args["kind"]][2]
    document = "query Record($id:Int!){row:" + operation + "(id:$id){id name link " + fields + " " + extra + "}}"
    row = civic.graphql("/api/graphql", document, id=args["id"])["row"]
    if row and extra:
        row[extra] = clean(row.get(extra), 2200)
    return records("CIViC", [row] if row else [])


@api.register({"view": choice("search", "drug", "target", "disease", "disease_drugs", "disease_targets"),
               "query": string("Keyword for search. Otherwise a ChEMBL drug, Ensembl gene or disease ontology ID.", 160),
               **PAGE}, ["view", "query"])
def open_targets(args):
    """Query Open Targets through named GraphQL lookups. Search for IDs, read drug or target metadata or explore disease associations and drug candidates. Development stages include investigational uses."""
    term, view = args["query"].strip(), args["view"]
    index, size = page_number(args)
    if view == "search":
        data = targets.graphql(OT, """query Find($q:String!,$p:Pagination!){
            search(queryString:$q,page:$p){total hits{id name entity score}}}""",
            q=term, p={"index": index, "size": size})["search"]
        return records("Open Targets", data["hits"], **page_info(index*size, size, data["total"], maximum=99999))
    if view == "drug":
        key = accession(term, r"CHEMBL\d{1,10}", "CHEMBL25")
        row = targets.graphql(OT, """query Drug($id:String!){drug(chemblId:$id){
            id name drugType description maximumClinicalStage}}""", id=key)["drug"]
    elif view == "target":
        key = accession(term, r"ENSG\d{11}", "ENSG00000157764")
        row = targets.graphql(OT, """query Target($id:String!){target(ensemblId:$id){
            id approvedSymbol approvedName biotype}}""", id=key)["target"]
    else:
        key = accession(term.replace(":", "_"), r"[A-Z][A-Z0-9]{1,19}_[A-Z0-9]+", "MONDO_0004979")
        if view == "disease_targets":
            row = targets.graphql(OT, """query Targets($id:String!,$p:Pagination!){
                disease(efoId:$id){id name associatedTargets(page:$p){count rows{score target{id approvedSymbol approvedName}}}}}""",
                id=key, p={"index": index, "size": size})["disease"]
            if row:
                result = row["associatedTargets"]
                return records("Open Targets", result["rows"], disease=row["name"],
                               **page_info(index*size, size, result["count"], maximum=99999))
        elif view == "disease_drugs":
            row = targets.graphql(OT, """query Candidates($id:String!){disease(efoId:$id){
                name drugAndClinicalCandidates{count rows{id maxClinicalStage drug{id name drugType}}}}}""",
                id=key)["disease"]
            if row:
                candidates = row["drugAndClinicalCandidates"]
                return page("Open Targets", candidates["rows"], args, disease=row["name"])
        else:
            row = targets.graphql(OT, """query Disease($id:String!){disease(efoId:$id){
                id name description therapeuticAreas{id name}}}""", id=key)["disease"]
    return records("Open Targets", [row] if row else [])


@api.register({"query": string("A single named GraphQL read on one line, e.g. query Drug($id:String!){drug(chemblId:$id){id name}}", 4000),
               "variables_json": string('Optional public variables as a JSON object, e.g. {"id":"CHEMBL25"}.', 2400)},
              ["query"])
def open_targets_query(args):
    """Read additional public fields from the Open Targets Platform GraphQL API. Prefer open_targets for common tasks. Provide a named query and a small selection of fields, with public identifiers only."""
    document = args["query"].strip()
    query = re.match(r"query\s+([A-Za-z_][A-Za-z0-9_]*)\s*[(\{]", document, re.ASCII)
    require(query and not re.search(r"\b(?:mutation|subscription)\b", document, re.ASCII),
            "Use a named GraphQL read query, without mutations or subscriptions.")
    try:
        variables = json.loads(args.get("variables_json", "{}"))
    except json.JSONDecodeError as exc:
        raise ValueError("Expected a JSON object in variables_json.") from exc
    require(isinstance(variables, dict), "Expected a JSON object in variables_json.")
    # Explicit operation selection binds execution to the leading named read. The
    # service parses the document and checks its schema before serving any data.
    operation = query[1]
    result = targets.get(OT, body={"query": document, "operationName": operation, "variables": variables})
    require(not result.get("errors") and isinstance(result.get("data"), dict),
            "Open Targets could not complete the query. Check the schema and variables.")
    return records("Open Targets", [result["data"]], operation=operation)


TOOLS = api.tools
invoke = api.invoke

if __name__ == "__main__":
    serve("clinical-genomics", TOOLS, invoke, "0.1.0")
