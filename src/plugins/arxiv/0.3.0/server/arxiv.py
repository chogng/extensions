#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import re
from urllib.parse import urlencode
from literature_mcp import identifiers
from literature_mcp import Client, SEARCH, clean, offset, page_info, serve, tool

client = Client("export.arxiv.org", interval=3)
TOOLS = [
    tool("search_preprints", "Search arXiv by keywords or field syntax such as ti:graph AND cat:cs.LG.",
         {**SEARCH, "sort": {"type": "string", "maxLength": 13,
          "enum": ["relevance", "submittedDate"], "default": "relevance"}}, ["query"]),
    tool("get_preprint", "Look up one to ten comma-separated arXiv IDs with optional versions, e.g. 1706.03762v1.",
         {"arxiv_id": {"type": "string", "maxLength": 900}}, ["arxiv_id"]),
]
ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV = "{http://arxiv.org/schemas/atom}"
OPENSEARCH = "{http://a9.com/-/spec/opensearch/1.1/}"


def identifier(value):
    value = re.sub(r"^(?:arxiv:\s*|https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/)", "", value.strip(), flags=re.I)
    value = value.removesuffix(".pdf")
    if not re.fullmatch(r"(?:\d{4}\.\d{4,5}|[a-zA-Z][a-zA-Z.-]*/\d{7})(?:v[1-9]\d*)?", value):
        raise ValueError("Expected an arXiv ID such as 1706.03762v1 or hep-th/9901001.")
    return value


def citation(entry):
    if entry.findtext(ATOM + "title", "").strip().casefold() == "error":
        raise ValueError("arXiv rejected the search expression or ID.")
    key = identifier(entry.findtext(ATOM + "id", ""))
    authors = [clean(a.text, 100) for a in entry.findall(ATOM + "author/" + ATOM + "name")]
    abstract = clean(entry.findtext(ATOM + "summary"), 4000)
    return {"arxiv_id": key, "title": clean(entry.findtext(ATOM + "title")),
            "type": "preprint", "authors": authors[:8], "authors_truncated": len(authors) > 8,
            "submitted": clean(entry.findtext(ATOM + "published"))[:10],
            "updated": clean(entry.findtext(ATOM + "updated"))[:10],
            "abstract": abstract[:3000], "abstract_truncated": len(abstract) > 3000,
            "categories": [clean(c.get("term")) for c in entry.findall(ATOM + "category")][:12],
            "doi": clean(entry.findtext(ARXIV + "doi")) or None,
            "journal_ref": clean(entry.findtext(ARXIV + "journal_ref")) or None,
            "url": "https://arxiv.org/abs/" + key, "pdf_url": "https://arxiv.org/pdf/" + key}


def invoke(name, args):
    if name == "get_preprint":
        keys = identifiers(args["arxiv_id"], identifier)
        params = {"id_list": ",".join(keys)}
        limit = len(keys)
    else:
        limit = args.get("limit", 5)
        query = args["query"].strip()
        if not re.search(r"\b(?:ti|au|abs|co|jr|cat|rn|all):", query):
            query = "all:" + query
        start = offset(args, maximum=30000 - limit)
        params = {"search_query": query, "max_results": limit, "start": start,
                  "sortBy": args.get("sort", "relevance"), "sortOrder": "descending"}
    feed = client.get("/api/query?" + urlencode(params), xml=True)
    if feed.tag != ATOM + "feed":
        raise ValueError("Expected an arXiv Atom feed.")
    records = [citation(e) for e in feed.findall(ATOM + "entry")[:limit]]
    if name == "get_preprint":
        missing = set(keys)
        for row in records:
            actual = row["arxiv_id"]
            matches = set(keys).intersection({actual, re.sub(r"v\d+$", "", actual)})
            if not matches:
                raise ValueError("arXiv returned a different paper or version.")
            missing -= matches
        return {"source": "arXiv", "records": records, "missing_ids": sorted(missing)}
    result = {"source": "arXiv", "records": records}
    if name == "search_preprints":
        total = feed.findtext(OPENSEARCH + "totalResults")
        result.update(page_info(start, limit, total, maximum=30000 - limit))
    return result


if __name__ == "__main__":
    serve("arxiv", TOOLS, invoke, "0.3.0")
