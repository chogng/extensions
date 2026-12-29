#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from urllib.parse import quote, unquote, urlsplit
from literature_mcp import (Catalog, Client, PAGE, accession, choice, offset, page, page_info,
                            page_number, pick, records, require, serve, string)

api = Catalog()
jaspar = Client("jaspar.elixir.no", interval=0.6)
unibind = Client("unibind.uio.no", interval=0.6, timeout=30)
BASE = "/api/v1/"


def catalog(provider, name, route, args, filters=None):
    number, size = page_number(args, 1)
    data = provider.get(BASE+route+"/", params={**(filters or {}), "page": number, "page_size": size})
    if "next" not in data:
        return page(name, data["results"], args)
    return records(name, data["results"][:size], **page_info(offset(args), size, data["count"]))


@api.register({"view": choice("matrices", "species", "taxa", "collections", "releases"),
               "query": string("Matrix name or accession."), "taxon": string("Taxonomic group, e.g. vertebrates."),
               "collection": string("Matrix collection, e.g. CORE."), **PAGE}, ["view"])
def browse_jaspar(args):
    """Browse JASPAR matrix records, species, taxonomic groups, collections or release notes. Text and group filters apply to matrices."""
    view = args["view"]
    filters = {"search": args.get("query"), "tax_group": args.get("taxon"), "collection": args.get("collection")}
    require(view == "matrices" or not any(filters.values()), "Use filters only in the matrices view.")
    route = {"matrices": "matrix", "taxa": "taxon"}.get(view, view)
    return catalog(jaspar, "JASPAR", route, args, filters)


@api.register({"matrix_id": string("JASPAR base ID for versions, e.g. MA0139, or versioned ID like MA0139.1.", 18)},
              ["matrix_id"])
def matrix_record(args):
    """List versions for a JASPAR base identifier or retrieve the annotations and published frequency table for an exact version."""
    key = accession(args["matrix_id"], r"[A-Z]{2}[0-9]{4,6}(?:\.[0-9]{1,3})?", "MA0139.1")
    if "." not in key:
        result = jaspar.get(BASE+"matrix/"+key+"/versions/")
        return records("JASPAR", result["results"])
    item = jaspar.get(BASE+"matrix/"+key+"/")
    require(item["matrix_id"] == key, "Different matrix returned.")
    return records("JASPAR", [pick(item, "matrix_id name collection version species tax_group type class family "
                                  "uniprot_ids pubmed_ids pfm sequence_logo")])


@api.register({"query": string("Text or transcription factor name."), "species": string("UniBind species filter."),
               "cell_line": string("Cell line label."), "jaspar_id": string("Versioned JASPAR ID."),
               **PAGE}, ["query"])
def search_binding_datasets(args):
    """Search UniBind transcription-factor binding site datasets and report peak counts, IDs and original links."""
    data = catalog(unibind, "UniBind", "datasets", args,
                   {"search": args["query"], **pick(args, "species cell_line jaspar_id")})
    for row in data["records"]:
        row["dataset_id"] = unquote(urlsplit(row["url"]).path.rstrip("/").split("/")[-1])
    return data


@api.register({"dataset_id": string("Dataset ID from search_binding_datasets.", 260)}, ["dataset_id"])
def get_binding_dataset(args):
    """Read UniBind dataset metadata, linked JASPAR entries and summary statistics for each binding-site collection."""
    key = args["dataset_id"]
    require("/" not in key and not key.startswith(".") and "\\" not in key, "Invalid UniBind dataset ID.")
    item = unibind.get(BASE+"datasets/"+quote(key, safe="")+"/")
    require(item["tf_id"] == key, "Different UniBind dataset returned.")
    row = pick(item, "tf_id tf_name cell_line identifier jaspar_id prediction_models total_peaks")
    row["collections"] = [{"model": model, **pick(summary, "jaspar_id jaspar_version total_tfbs summary_plot_url")}
                          for section in item.get("tfbs", []) for model, values in section.items()
                          for summary in values][:20]
    return records("UniBind", [row])


TOOLS = api.tools
invoke = api.invoke

if __name__ == "__main__":
    serve("regulation", TOOLS, invoke, "0.1.0")
