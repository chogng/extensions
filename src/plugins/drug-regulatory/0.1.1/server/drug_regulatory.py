#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import re
from literature_mcp import (Catalog, Client, NotFound, PAGE, SEARCH, accession, choice, clean, offset, page_info,
                            pick, records, require, serve, string)

client = Client("api.fda.gov", interval=0.6, timeout=30, max_bytes=7 * 1024 * 1024)
api = Catalog()
APP = "/drug/drugsfda.json"
LABEL = "/drug/label.json"
SOURCES = {APP: "openFDA Drugs@FDA", LABEL: "openFDA drug labels"}
COUNT_FIELDS = {"form": "products.dosage_form.exact", "route": "products.route.exact",
                "brand": "products.brand_name.exact", "company": "openfda.manufacturer_name.exact",
                "class": "openfda.pharm_class_epc.exact", "submission_dates": "submissions.submission_status_date"}
QUERY_FIELDS = {"ingredient": "products.active_ingredients.name", "brand": "products.brand_name",
                "sponsor": "sponsor_name", "class": "openfda.pharm_class_epc"}
FILTER = choice(*QUERY_FIELDS, description="Field to search. Default ingredient.")


def quoted(text):
    return '"' + text.strip().replace("\\", "\\\\").replace('"', '\\"') + '"'


def request(endpoint, term, args, count=None):
    start, size = offset(args, 25000), args.get("limit", 5)
    params = {"search": term, "limit": size}
    if count:
        params["count"] = count
    else:
        params["skip"] = start
    try:
        reply = client.get(endpoint, params=params)
    except NotFound:
        return [], {"total": 0}
    meta = reply["meta"]
    info = {"last_updated": meta.get("last_updated")}
    if count:
        info.update(grouped_by=count, truncated=len(reply["results"]) >= size)
    else:
        info.update(page_info(start, size, meta["results"]["total"], maximum=25000))
    return reply["results"][:size], info


def application(item, details=False):
    row = pick(item, "application_number sponsor_name")
    products = item.get("products") or []
    row["products"] = [pick(p, "product_number brand_name dosage_form route active_ingredients marketing_status "
                            "reference_drug reference_standard te_code") for p in products[:20 if details else 4]]
    row["products_truncated"] = len(products) > len(row["products"])
    if details:
        submissions = sorted(item.get("submissions", []), key=lambda a: a.get("submission_status_date", ""), reverse=True)
        row["submissions"] = [pick(v, "submission_type submission_number submission_status submission_status_date "
                                    "submission_class_code_description") for v in submissions[:15]]
        row["submissions_truncated"] = len(submissions) > 15
    return row


@api.register({**SEARCH, "field": FILTER, "generic_only": {"type": "boolean",
              "description": "Restrict to abbreviated new drug applications (ANDA)."}}, ["query"])
def search_applications(args):
    """Search openFDA for Drugs@FDA applications by ingredient, brand, sponsor or class. For generic candidates, filter by ingredient and generic_only. Compare form, strength and FDA equivalence codes before drawing conclusions."""
    term = QUERY_FIELDS[args.get("field", "ingredient")] + ":" + quoted(args["query"])
    if args.get("generic_only"):
        term += " AND application_number:ANDA*"
    items, info = request(APP, term, args)
    if args.get("generic_only"):
        require(all(v["application_number"].startswith("ANDA") for v in items), "Unexpected application type.")
    return records(SOURCES[APP], [application(item) for item in items], **info,
                   scope="Reported products. A match does not establish interchangeability.")


@api.register({"number": string("Application number, such as ANDA075231.", 16)}, ["number"])
def get_application(args):
    """Use openFDA to retrieve Drugs@FDA application details, reported products and recent submission statuses by NDA, ANDA or BLA number."""
    number = accession(args["number"], r"(?:ANDA|NDA|BLA)\d{4,9}", "ANDA075231")
    items, info = request(APP, "application_number:" + number, {"limit": 1})
    require(items and items[0]["application_number"] == number, "No matching application.")
    return records(SOURCES[APP], [application(items[0], True)], **info)


@api.register({"query": SEARCH["query"], "field": FILTER, "group": choice("total", *COUNT_FIELDS),
               "limit": PAGE["limit"]}, ["group"])
def application_counts(args):
    """Count matching Drugs@FDA applications in openFDA or summarize forms, routes, brands, manufacturers, pharmacologic classes and submission dates. One application may contribute to several groups."""
    require("query" in args or "field" not in args, "Provide a query when selecting a field.")
    term = QUERY_FIELDS[args.get("field", "ingredient")] + ":" + quoted(args["query"]) if "query" in args else None
    if args["group"] == "total":
        _, meta = request(APP, term, {"limit": 1})
        return records(SOURCES[APP], [{"applications": meta["total"]}], last_updated=meta.get("last_updated"))
    rows, info = request(APP, term, args, COUNT_FIELDS[args["group"]])
    return records(SOURCES[APP], rows, **info)


@api.register({**SEARCH, "field": choice("generic", "brand", "application"),
               "section": choice("purpose", "indications_and_usage", "warnings", "contraindications",
                                 "adverse_reactions", "boxed_warning")}, ["query"])
def search_labels(args):
    """Search openFDA for drug labels by generic name, brand or application. Return a bounded excerpt and the full official label link. For research only."""
    field = {"generic": "generic_name", "brand": "brand_name", "application": "application_number"}[args.get("field", "generic")]
    items, info = request(LABEL, "openfda." + field + ":" + quoted(args["query"]), args)
    section = args.get("section", "indications_and_usage")
    rows = []
    for item in items:
        text = clean(" ".join(item.get(section) or []), 1801)
        key = require(re.fullmatch(r"[0-9a-fA-F-]{36}", item["set_id"]), "Invalid label identifier.")[0]
        rows.append({**pick(item, "id set_id effective_time version"),
                     **pick(item.get("openfda", {}), "application_number brand_name generic_name manufacturer_name"),
                     "section": section, "excerpt": text[:1800] or None, "truncated": len(text) > 1800,
                     "url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=" + key})
    return records(SOURCES[LABEL], rows, **info)


TOOLS = api.tools
invoke = api.invoke

if __name__ == "__main__":
    serve("drug-regulatory", TOOLS, invoke, "0.1.1")
