#!/usr/bin/env python3
import re
import sys
from pathlib import Path
from urllib.parse import urlencode

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from literature_mcp import Catalog, PAGE, choice, string, pick, page, require
from literature_mcp import Client, SEARCH, accession, clean, serve, tool

client = Client("clinicaltrials.gov", interval=0.25)
FIELDS = ("NCTId,BriefTitle,OverallStatus,StudyType,Phase,LeadSponsorName,Condition,EnrollmentCount,"
          "EnrollmentType,StartDate,CompletionDate,CompletionDateType,LastUpdatePostDate,HasResults")
DETAILS = FIELDS + ",EligibilityModule,OverallOfficial,CollaboratorName,BriefSummary,ReferencePMID,ReferenceType"
TOOLS = [
    tool("search_studies", "Search ClinicalTrials.gov for registrations by topic, sponsor, eligibility criteria or investigator name. "
         "Status and results availability describe registry records.",
         {**SEARCH, "field": choice("all", "sponsor", "investigator", "eligibility"), "status": {"type": "string", "maxLength": 32,
          "enum": ["RECRUITING", "NOT_YET_RECRUITING", "ACTIVE_NOT_RECRUITING", "COMPLETED",
                   "ENROLLING_BY_INVITATION", "SUSPENDED", "TERMINATED", "WITHDRAWN", "UNKNOWN"]}}, ["query"]),
    tool("get_study", "Check one ClinicalTrials.gov registration by NCT number, with summary and linked "
         "PubMed references. Background references need not report this study's results.",
         {"nct_id": {"type": "string", "maxLength": 11}}, ["nct_id"]),
]


def nct_id(value):
    return accession(value, r"NCT[0-9]{8}", "NCT01234567")


def record(study, expected=None):
    protocol = study["protocolSection"]
    identity = protocol["identificationModule"]
    key = nct_id(identity["nctId"])
    if expected and expected != key:
        raise ValueError("ClinicalTrials.gov returned a different NCT number.")
    status = protocol.get("statusModule") or {}
    design = protocol.get("designModule") or {}
    enrollment = design.get("enrollmentInfo") or {}
    sponsor = (protocol.get("sponsorCollaboratorsModule") or {}).get("leadSponsor") or {}
    completion = status.get("completionDateStruct") or {}
    row = {"nct_id": key, "title": clean(identity.get("briefTitle")),
           "url": "https://clinicaltrials.gov/study/" + key, "status": status.get("overallStatus"),
           "study_type": design.get("studyType"), "phases": design.get("phases") or [],
           "conditions": [clean(c) for c in (protocol.get("conditionsModule") or {}).get("conditions", [])[:10]],
           "lead_sponsor": clean(sponsor.get("name")), "enrollment": enrollment.get("count"),
           "enrollment_type": enrollment.get("type"), "start": (status.get("startDateStruct") or {}).get("date"),
           "completion": completion.get("date"), "completion_type": completion.get("type"),
           "updated": (status.get("lastUpdatePostDateStruct") or {}).get("date"),
           "has_results": study.get("hasResults")}
    officials = protocol.get("contactsLocationsModule", {}).get("overallOfficials", [])
    if officials:
        row["investigators"] = [pick(person, "name role affiliation") for person in officials[:12]]
    if "eligibilityModule" in protocol:
        eligibility = protocol["eligibilityModule"]
        row["eligibility"] = pick(eligibility, "minimumAge maximumAge sex healthyVolunteers stdAges")
        criteria = clean(eligibility.get("eligibilityCriteria"), 2401)
        row.update(criteria=criteria[:2400], criteria_truncated=len(criteria) > 2400)
    collaborators = protocol.get("sponsorCollaboratorsModule", {}).get("collaborators", [])
    if collaborators:
        row["collaborators"] = [clean(r.get("name")) for r in collaborators[:10]]
    if expected:
        summary = clean((protocol.get("descriptionModule") or {}).get("briefSummary"), 2001)
        refs = (protocol.get("referencesModule") or {}).get("references") or []
        papers = [{"pmid": r["pmid"], "type": clean(r.get("type"))} for r in refs
                  if re.fullmatch(r"[1-9][0-9]{0,9}", r.get("pmid") or "")]
        row.update(summary=summary[:2000], summary_truncated=len(summary) > 2000,
                   publications=papers[:20], publications_truncated=len(papers) > 20)
    return row


def base_invoke(name, args):
    if name == "get_study":
        key = nct_id(args["nct_id"])
        study = client.get(f"/api/v2/studies/{key}?" + urlencode({"fields": DETAILS}))
        return {"source": "ClinicalTrials.gov", "records": [record(study, key)]}
    limit = args.get("limit", 5)
    params = {**registry_fields(args), "pageSize": limit, "countTotal": "true"}
    if "status" in args:
        params["filter.overallStatus"] = args["status"]
    if "cursor" in args:
        params["pageToken"] = args["cursor"]
    data = client.get("/api/v2/studies?" + urlencode(params))
    result = {"source": "ClinicalTrials.gov", "records": [record(s) for s in data["studies"][:limit]]}
    # The registry only includes the count on the first page.
    if "totalCount" in data:
        result["total"] = data["totalCount"]
    if data.get("nextPageToken"):
        result["next_cursor"] = data["nextPageToken"]
    return result


api = Catalog()

def registry_fields(args):
    """Use a single registry field for specialized searches."""
    mode, query = args.get("field", "all"), args["query"]
    params = {"query.term": query, "fields": FIELDS}
    if mode == "sponsor":
        params = {"query.spons": query, "fields": FIELDS + ",CollaboratorName"}
    if mode == "investigator":
        params.update({"query.term": "AREA[OverallOfficialName]" + query, "fields": FIELDS + ",OverallOfficial"})
    if mode == "eligibility":
        params.update({"query.term": "AREA[EligibilityCriteria]" + query, "fields": FIELDS + ",EligibilityModule"})
    return params


@api.register({"nct_id": string("ClinicalTrials.gov identifier, e.g. NCT06654206.", 11), **PAGE}, ["nct_id"])
def study_endpoints(args):
    """Compare planned primary, secondary and other endpoints to posted outcome measures. Matches use exact normalized titles, not a clinical assessment."""
    key = nct_id(args["nct_id"])
    study = client.get(f"/api/v2/studies/{key}", params={"fields": "NCTId,OutcomesModule,OutcomeMeasuresModule"})
    proto = study["protocolSection"]
    require(proto["identificationModule"]["nctId"] == key, "ClinicalTrials.gov returned a different trial.")
    posted = study.get("resultsSection", {}).get("outcomeMeasuresModule", {}).get("outcomeMeasures", [])
    rows, matched = [], set()
    for kind in ("primary", "secondary", "other"):
        for item in proto.get("outcomesModule", {}).get(kind + "Outcomes", []):
            title = clean(item.get("measure"), 1500)
            row = {"planned": kind, "measure": title, "time_frame": clean(item.get("timeFrame")),
                   "description": clean(item.get("description"), 1000)}
            results = [i for i, result in enumerate(posted)
                       if title and title.casefold() == clean(result.get("title"), 1500).casefold()]
            matched.update(results)
            row["reported_matches"] = [pick(posted[i], "type timeFrame units paramType dispersionType") for i in results[:8]]
            rows.append(row)
    for i, item in enumerate(posted):
        if i not in matched:
            rows.append({"planned": None, "reported": pick(item, "title type timeFrame units paramType dispersionType")})
    return page("ClinicalTrials.gov", rows, args, nct_id=key, posted_measures=len(posted),
                url="https://clinicaltrials.gov/study/" + key, matched_by="normalized outcome title")



base_tools = frozenset(spec["name"] for spec in TOOLS)
TOOLS.extend(api.tools)


def invoke(name, args):
    if name in base_tools:
        return base_invoke(name, args)
    return api.invoke(name, args)


if __name__ == "__main__":
    serve("clinical-trials", TOOLS, invoke, "0.2.0")
