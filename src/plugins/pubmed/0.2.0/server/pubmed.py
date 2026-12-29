#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import re
from urllib.parse import urlencode
from literature_mcp import Client, SEARCH, clean, offset, page_info, serve, tool

# Share the keyless three-requests-per-second budget with GEO.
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


def invoke(name, args):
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


if __name__ == "__main__":
    serve("pubmed", TOOLS, invoke, "0.2.0")
