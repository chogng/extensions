#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import re
from urllib.parse import urlencode
from literature_mcp import Catalog, PAGE, choice, string, records, pick, require, ServiceUnavailable, NotFound
from literature_mcp import Client, SEARCH, clean, offset, page_info, serve, tool

# Leave room for the independently installed GEO plugin on the same IP.
client = Client("eutils.ncbi.nlm.nih.gov", interval=1)
TOOLS = [
    tool("search_articles", "Search PubMed by topic or PubMed field syntax. Returns PMIDs and abstracts when available.",
         SEARCH, ["query"]),
    tool("get_article", "Retrieve a PubMed record by PMID, including abstract and available DOI and PMC link.",
         {"pmid": {"type": "string", "maxLength": 10}}, ["pmid"]),
]


def text(node):
    return "".join(node.itertext()) if node is not None else ""


def citation(article):
    book = article.tag == "PubmedBookArticle"
    doc = article.find("BookDocument" if book else "MedlineCitation")
    record = doc if book else doc.find("Article")
    venue = record.find("Book" if book else "Journal")
    pmid = doc.findtext("PMID")
    id_path = "BookDocument" if book else "PubmedData"
    identifiers = {a.get("IdType"): clean(a.text)
                   for a in article.findall(id_path + "/ArticleIdList/ArticleId")}
    authors = []
    for author in record.findall("AuthorList/Author"):
        name = author.findtext("CollectiveName") or " ".join(filter(None, (
            author.findtext("ForeName") or author.findtext("Initials"), author.findtext("LastName"))))
        if name:
            authors.append(clean(name, 100))
    abstract = " ".join((a.get("Label") + ": " if a.get("Label") else "") + text(a)
                        for a in record.findall("Abstract/AbstractText"))
    abstract = clean(abstract, 4000)
    date = venue.find("PubDate" if book else "JournalIssue/PubDate") if venue is not None else None
    year = (date.findtext("Year") or date.findtext("MedlineDate")) if date is not None else None
    pmc = identifiers.get("pmc", "")
    return {"pmid": pmid, "title": clean(text(record.find("ArticleTitle"))),
            "venue": clean(text(venue.find("BookTitle" if book else "Title"))) if venue is not None else "",
            "year": int(year[:4]) if year and year[:4].isdigit() else None,
            "authors": authors[:8], "authors_truncated": len(authors) > 8,
            "publication_types": [clean(a.text) for a in record.findall("PublicationTypeList/PublicationType")],
            "abstract": abstract[:3000] or None, "abstract_truncated": len(abstract) > 3000,
            "doi": identifiers.get("doi"), "url": "https://pubmed.ncbi.nlm.nih.gov/" + pmid + "/",
            "pmc_url": "https://pmc.ncbi.nlm.nih.gov/articles/" + pmc + "/" if re.fullmatch(r"PMC\d+", pmc) else None}


def endpoint(action, **params):
    return "/entrez/eutils/" + action + ".fcgi?" + urlencode({"db": "pubmed", **params, "tool": "ash_literature"})


def base_invoke(name, args):
    page = {}
    if name == "get_article":
        ids = [args["pmid"].strip()]
    else:
        limit = args.get("limit", 5)
        start = offset(args, maximum=9999 - limit)
        result = client.get(endpoint("esearch", term=args["query"], retmax=limit, retstart=start,
                                     retmode="json", sort="relevance"))["esearchresult"]
        if result.get("errorlist") or result.get("ERROR"):
            raise ValueError("PubMed could not interpret all search terms. Check spelling and field tags.")
        ids = result["idlist"][:limit]
        page = page_info(start, limit, result.get("count"), maximum=9999 - limit)
    return fetch_articles(ids, page)


def fetch_articles(ids, page):
    if any(not re.fullmatch(r"[1-9][0-9]{0,9}", key) for key in ids):
        raise ValueError("Expected a numeric PubMed identifier.")
    found = {}
    if ids:
        root = client.get(endpoint("efetch", id=",".join(ids), retmode="xml"), xml=True)
        if root.tag != "PubmedArticleSet" or root.find("ERROR") is not None:
            raise ValueError("PubMed could not retrieve these articles.")
        for article in root:
            if article.tag in ("PubmedArticle", "PubmedBookArticle"):
                row = citation(article)
                if row["pmid"] not in ids:
                    raise ValueError("PubMed returned a different PMID.")
                found[row["pmid"]] = row
    return {"source": "PubMed", "records": [found[key] for key in ids if key in found],
            "missing_pmids": [key for key in ids if key not in found], **page}


api = Catalog()

matcher = Client("pubmed.ncbi.nlm.nih.gov", interval=1)
europe = Client("www.ebi.ac.uk", interval=0.5, timeout=32)
full_text = Client("www.ncbi.nlm.nih.gov", interval=1, max_bytes=6 * 1024 * 1024, timeout=30)
pmc = Client("pmc.ncbi.nlm.nih.gov", interval=1, timeout=22)
ARTICLE = string("PMID, PMCID with PMC prefix or DOI.", 250)


def article_filter(value):
    token = value.strip()
    if re.fullmatch(r"PMC[1-9][0-9]{0,9}", token, re.I):
        return "pmcid", token.upper(), "PMCID:" + token.upper()
    if re.fullmatch(r"[1-9][0-9]{0,9}", token):
        return "pmid", token, f"EXT_ID:{token} AND SRC:MED"
    from literature_mcp import normalize_doi
    doi = normalize_doi(token)
    require('"' not in doi and "\\" not in doi, "Unsupported punctuation in DOI.")
    return "doi", doi, f'DOI:"{doi}"'


def europe_identifiers(field, expected, term):
    data = europe.get("/europepmc/webservices/rest/search", params={
        "query": term, "resultType": "core", "pageSize": 4, "format": "json"})
    rows = []
    for item in data["resultList"]["result"]:
        if str(item.get(field, "")).casefold() != expected.casefold():
            continue
        row = pick(item, "pmid pmcid doi title authorString pubYear license isOpenAccess inPMC")
        row["url"] = "https://europepmc.org/article/" + item["source"] + "/" + item["id"]
        rows.append(row)
    return rows


@api.register({"citation": string("Bibliographic citation with author, title, journal, year and pages.", 600)},
              ["citation"])
def match_citation(args):
    """Find candidate PMIDs by a free-text citation with NCBI's citation matcher. Check each candidate against the supplied citation."""
    data = matcher.get("/api/citmatch/", params={"method": "heuristic", "raw-text": args["citation"]})
    require(data.get("success"), "Citation matching failed. Include the title, journal and year.")
    matches = data["result"]["uids"]
    ids = [str(item["pubmed"]) for item in matches[:5]]
    return fetch_articles(ids, {"candidates": len(matches), "truncated": len(matches) > len(ids)})


def pmc_metadata(pmcid):
    require(re.fullmatch(r"PMC[1-9][0-9]{0,9}", pmcid), "Invalid PMC accession.")
    identifier = "oai:pubmedcentral.nih.gov:" + pmcid[3:]
    data = pmc.get("/api/oai/v1/mh/", xml=True, params={
        "verb": "GetRecord", "identifier": identifier, "metadataPrefix": "pmc_fm"})
    header = data.find(".//{*}record/{*}header")
    meta = data.find(".//{*}article-meta")
    require(header is not None and header.findtext("{*}identifier") == identifier and meta is not None,
            "PMC did not return the requested metadata.")
    ids = {node.get("pub-id-type"): clean(node.text) for node in meta.findall("{*}article-id")}
    require(ids.get("pmcid") == pmcid, "PMC returned a different article.")
    licenses = meta.findall("{*}permissions/{*}license")
    links = [node.get("{http://www.w3.org/1999/xlink}href") for node in licenses]
    is_open = any(node.text == "pmc-open" for node in header.findall("{*}setSpec"))
    return {**pick(ids, "pmid pmcid doi"), "inPMC": "Y", "isOpenAccess": "Y" if is_open else "unknown",
            "license": next((link for link in links if link), None),
            "rights": clean(text(meta.find("{*}permissions")), 1400) or None,
            "title": clean(text(meta.find("{*}title-group/{*}article-title"))),
            "pubYear": meta.findtext("{*}pub-date/{*}year"),
            "url": "https://pmc.ncbi.nlm.nih.gov/articles/" + pmcid + "/"}


def ncbi_identifiers(field, expected):
    if field == "pmcid":
        return records("NCBI PMC", [pmc_metadata(expected)])
    if field == "pmid":
        ids = [expected]
    else:
        data = client.get(endpoint("esearch", term=f'"{expected}"[AID]', retmax=4, retmode="json"))
        search = data["esearchresult"]
        require(not search.get("ERROR") and not search.get("errorlist"), "PubMed rejected the DOI search.")
        ids = search["idlist"][:4]
    rows = []
    for item in fetch_articles(ids, {})["records"]:
        if (item.get(field) or "").casefold() != expected.casefold():
            continue
        row = pick(item, "pmid doi title url")
        row["pubYear"] = str(item["year"]) if item.get("year") else None
        if item.get("pmc_url"):
            pmcid = item["pmc_url"].rstrip("/").split("/")[-1]
            row["pmcid"] = pmcid
            try:
                metadata = pmc_metadata(pmcid)
            except (ServiceUnavailable, NotFound):
                row["rights_unavailable"] = True
            else:
                require(metadata.get("pmid", row["pmid"]) == row["pmid"], "PMC returned a different PMID.")
                row.update(pick(metadata, "inPMC isOpenAccess license rights"))
        rows.append(row)
    return records("NCBI PubMed and PMC", rows)


@api.register({"identifier": ARTICLE, "index": choice("auto", "europe_pmc", "ncbi")}, ["identifier"])
def resolve_article(args):
    """Convert PMID, PMCID and DOI and check reported access and license information. Auto uses Europe PMC with NCBI as a fallback after server errors. Missing rights information grants no reuse rights."""
    field, expected, term = article_filter(args["identifier"])
    provider = args.get("index", "auto")
    if provider == "ncbi":
        return ncbi_identifiers(field, expected)
    try:
        return records("Europe PMC", europe_identifiers(field, expected, term))
    except ServiceUnavailable:
        if provider != "auto":
            raise
        result = ncbi_identifiers(field, expected)
        result["note"] = "Europe PMC is unavailable. NCBI coverage is limited to PubMed and PMC."
        return result


@api.register({"pmid": string("Numeric PubMed ID.", 10), **PAGE}, ["pmid"])
def related_articles(args):
    """Find related PubMed records in the order returned by NCBI ELink, including abstracts."""
    key = require(re.fullmatch(r"[1-9][0-9]{0,9}", args["pmid"]), "Expected a numeric PMID.")[0]
    data = client.get(endpoint("elink", id=key, dbfrom="pubmed", retmode="json",
                               linkname="pubmed_pubmed", cmd="neighbor"))
    links = data["linksets"][0]
    require(links["ids"] == [key] and not links.get("ERROR"), "PubMed could not resolve that PMID.")
    ids = [str(i) for group in links.get("linksetdbs", []) if group["linkname"] == "pubmed_pubmed"
           for i in group.get("links", []) if str(i) != key]
    start, size = offset(args), args.get("limit", 5)
    return fetch_articles(ids[start:start + size], page_info(start, size, len(ids)))


@api.register({"pmcid": string("Open-access article identifier, for example PMC1182327.", 13),
               "cursor": PAGE["cursor"]}, ["pmcid"])
def read_open_article(args):
    """Read a page of open-access full text from NCBI BioC with the source license. The cursor counts characters in the extracted text, excluding figures and references."""
    key = require(re.fullmatch(r"PMC[1-9][0-9]{0,9}", args["pmcid"].upper()), "Use a PMCID with PMC prefix.")[0]
    data = full_text.get(f"/research/bionlp/RESTful/pmcoa.cgi/BioC_json/{key}/unicode")
    require(isinstance(data, list) and data and data[0].get("documents"), "No open-access article in BioC.")
    article = data[0]["documents"][0]
    require(article["id"] == key, "BioC returned a different article.")
    passages = article["passages"]
    first = passages[0]["infons"]
    license_text = next((p["infons"]["license"] for p in passages if p.get("infons", {}).get("license")), None)
    content = "\n".join(p["text"] for p in passages if p.get("text")
                        and p["infons"].get("section_type") not in ("REF", "FIG", "TABLE"))
    start = offset(args, maximum=6000000)
    require(start < len(content), "No text at that offset. Check article availability or the cursor.")
    return records("PMC Open Access BioC", [{"pmcid": key, "title": clean(passages[0].get("text")),
                   "doi": first.get("article-id_doi"), "license_notice": clean(license_text, 1800) or None,
                   "url": f"https://pmc.ncbi.nlm.nih.gov/articles/{key}/", "text": content[start:start+6000],
                   "character_offset": start}], **page_info(start, 6000, len(content), maximum=6000000))



base_tools = frozenset(spec["name"] for spec in TOOLS)
TOOLS.extend(api.tools)


def invoke(name, args):
    if name in base_tools:
        return base_invoke(name, args)
    return api.invoke(name, args)


if __name__ == "__main__":
    serve("pubmed", TOOLS, invoke, "0.3.0")
