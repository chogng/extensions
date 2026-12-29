#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import re
from literature_mcp import (Catalog, Client, SEARCH, accession, choice, clean, offset, page, page_info,
                            pick, records, require, serve, string)

api = Catalog()
grants = Client("api.grants.gov", interval=1, timeout=28)
registry = Client("www.antibodyregistry.org", interval=0.5, timeout=28)
SOURCE = "Antibody Registry"


@api.register({**SEARCH, "status": choice("posted", "forecasted", "closed", "archived"),
               "agency": string("Optional agency code such as NSF.", 40)}, ["query"])
def search_grants(args):
    """Find US Grants.gov opportunities by keyword and agency. Default status is posted. Dates are the values reported by the agency."""
    start, size = offset(args), args.get("limit", 5)
    params = {"keyword": args["query"], "rows": size, "startRecordNum": start,
              "oppStatuses": args.get("status", "posted")}
    if "agency" in args:
        params["agencies"] = args["agency"]
    reply = grants.get("/v1/api/search2", body=params)
    require(reply["errorcode"] == 0 and not reply["data"].get("errorMsgs"), "Grants.gov rejected the search.")
    data = reply["data"]
    require(int(data["startRecord"]) == start, "Grants.gov did not return the requested page.")
    rows = []
    for item in data.get("oppHits", [])[:size]:
        key = accession(str(item["id"]), r"\d{1,12}", "334326")
        rows.append({**pick(item, "number title agencyCode agency openDate closeDate oppStatus docType cfdaList"),
                     "id": key, "url": "https://www.grants.gov/search-results-detail/" + key})
    return records("Grants.gov", rows, **page_info(start, size, data["hitCount"]))


def antibody(row):
    key = accession(str(row["accession"]), r"\d{1,12}", "10682769")
    return {**pick(row, "abName catalogNum vendorName abTarget clonality sourceOrganism targetSpecies numOfCitation status"),
            "rrid": "RRID:AB_" + key, "url": "https://www.antibodyregistry.org/AB_" + key}


@api.register({**SEARCH, "match": choice("text", "catalog"),
               "vendor": string("Optional exact vendor name for catalog lookup.")}, ["query"])
def search_antibodies(args):
    """Search Antibody Registry records by keyword or exact catalog number. Catalog mode checks identifiers in the first 100 public text matches."""
    exact = args.get("match") == "catalog"
    require(exact or "vendor" not in args, "Vendor matching requires catalog mode.")
    start, size = offset(args), args.get("limit", 5)
    require(start % size == 0 and start+size <= 500, "Keep the original limit within the public 500-row window.")
    value = args["query"].strip()
    data = registry.get("/api/fts-antibodies", params={
        "q": value, "size": 100 if exact else size, "page": 1 if exact else start // size + 1})
    total = int(data["totalElements"])
    if exact:
        rows = [antibody(row) for row in data["items"] if str(row.get("catalogNum")).casefold() == value.casefold()
                and ("vendor" not in args or clean(row.get("vendorName")).casefold() == args["vendor"].casefold())]
        return page(SOURCE, rows, args, candidates_checked=len(data["items"]), candidates_total=total,
                    candidates_truncated=total > len(data["items"]))
    return records(SOURCE, [antibody(row) for row in data["items"][:size]],
                   **page_info(start, size, total, maximum=500-size))


@api.register({"rrid": string("RRID such as RRID:AB_10682769 or AB_10682769.", 30)}, ["rrid"])
def get_antibody(args):
    """Resolve an antibody RRID to its registry record. Check the vendor and catalog number before citing it."""
    key = re.sub(r"^(?:RRID:)?AB_", "", args["rrid"], flags=re.I)
    key = accession(key, r"[1-9]\d{0,11}", "10682769")
    result = registry.get("/api/antibodies/" + key)
    rows = [antibody(row) for row in result if str(row.get("accession")) == key]
    return records(SOURCE, require(rows, "No exact RRID match."))


@api.register({})
def registry_statistics(args):
    """Return the size and last update date reported by the Antibody Registry."""
    data = registry.get("/api/datainfo")
    return records(SOURCE, [{"total": int(data["total"]), "last_update": data["lastupdate"]}])


TOOLS = api.tools
invoke = api.invoke

if __name__ == "__main__":
    serve("research-resources", TOOLS, invoke, "0.1.0")
