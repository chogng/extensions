#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import csv
import io
import re
import time
from literature_mcp import (Catalog, Client, PAGE, TransportError, choice, identifiers, integer, page,
                            pick, records, require, serve, string)

api = Catalog()
cart = Client("cartblanche22.docking.org", interval=0.9, timeout=35, max_bytes=7*1024*1024)
world = Client("sw.docking.org", interval=1, timeout=25, max_bytes=3*1024*1024)
SOURCE = "ZINC CartBlanche22"
IDS = string("One to five full, case-sensitive ZINC IDs separated by commas.", 120)
CATALOG_CODE = string("One supplier catalog code as listed in ZINC.", 100)
TASK = string("Task ID from an earlier pending or paged CartBlanche22 result.", 36)


def zinc_id(value):
    require(re.fullmatch(r"ZINC[A-Za-z0-9]{12}", value), "Use a case-sensitive 16-character ZINC accession.")
    return value


def supplier(value):
    require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:+-]{0,99}", value), "Invalid catalog code.")
    return value


def project(item, source, code=None):
    row = pick(item, "zinc_id smiles mol_formula")
    row["collection"] = source
    row["properties"] = pick(item.get("tranche_details") or {}, "heavy_atoms inchikey logp mwt")
    catalogs = [pick(v, "supplier_code catalog_name") for v in item.get("catalogs") or []
                if not code or v.get("supplier_code") == code]
    row.update(catalogs=catalogs[:20], catalog_count=len(catalogs))
    tranche = item.get("tranche") or {}
    name = (tranche.get("h_num") or "") + (tranche.get("p_num") or "") or item.get("tranche_name") or ""
    if re.fullmatch(r"H\d{2}[PM]\d{3}", name):
        row.update(tranche=name, archive={"repository": "https://files.docking.org/zinc22/",
                                        "path_pattern": f"zinc-22*/{name[:3]}/{name}/",
                                        "scope": "Tranche directory pattern. Individual 3D file availability varies."})
    return row


def result(task, args, code=None):
    require(re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", task), "Invalid CartBlanche22 task ID.")
    for delay in (0, 2, 4, 6, 8):
        if delay:
            time.sleep(delay)
        try:
            data = cart.get("/search/result/" + task)
        except TransportError:
            break
        if data["status"] == "SUCCESS":
            payload = data["result"]
            matches = [project(item, db, code) for db in ("zinc22", "zinc20")
                       for item in payload.get(db) or [] if isinstance(item, dict) and item.get("zinc_id")]
            if code:
                matches = [v for v in matches if v["catalog_count"]]
            return page(SOURCE, matches, args, task_id=task, status="complete")
        require(data["status"] in ("PENDING", "STARTED", "PROGRESS", "RUNNING", "RETRY"),
                "ZINC could not finish this search. Try again later.")
    return records(SOURCE, [], status="pending", task_id=task,
                   note="Resume this search with check_search after a delay. The server has not returned matches yet.")


def submit(path, form, args, code=None):
    task = cart.get("/" + path + ".txt", form=form)["task"]
    return result(task, args, code)


def by_ids(value, args, code=None):
    keys = identifiers(value, zinc_id, 5)
    return submit("substances", {"zinc_ids": ",".join(keys),
                  "output_fields": "zinc_id,smiles,tranche,tranche_name,catalogs,tranche_details"}, args, code)


@api.register({"ids": IDS}, ["ids"])
def get_substances(args):
    """Look up ZINC22 and legacy ZINC20 IDs, structures, catalog references and the 3D archive directory pattern when a tranche exists. No files are downloaded."""
    return by_ids(args["ids"], args)


@api.register({"code": CATALOG_CODE, "candidate_ids": IDS}, ["code"])
def search_supplier(args):
    """Find ZINC compounds by supplier code. Optionally restrict the search to known candidate ZINC IDs and verify their catalog links. A pending search can be resumed by task ID."""
    code = supplier(args["code"])
    if "candidate_ids" in args:
        return by_ids(args["candidate_ids"], args, code)
    return submit("catitems", {"supplier_codes": code}, args)


@api.register({"task_id": TASK, "code": CATALOG_CODE, **PAGE}, ["task_id"])
def check_search(args):
    """Resume a pending CartBlanche22 search or page a finished result using its task_id. Pass the same code for a catalog-restricted search."""
    return result(args["task_id"], args, supplier(args["code"]) if "code" in args else None)


def smallworld(term, distance, limit):
    # The public all-ZINC SmallWorld index supplies a separate release from ZINC22.
    data = world.get("/search/view", params={"smi": term, "db": "all-zinc.smi.anon", "fmt": "tsv",
                     "dist": distance, "sdist": distance, "length": limit, "start": 0}, text=True)
    rows = []
    reader = csv.reader(io.StringIO(data), delimiter="\t")
    header = next(reader, [])
    require(header[:1] == ["Smiles"] and header[-2:] == ["Dist", "AnonDist"], "Unexpected SmallWorld response.")
    for row in reader:
        if len(row) < 5:
            continue
        smiles, _, code = row[0].rpartition(" ")
        if re.fullmatch(r"ZINC[A-Za-z0-9]{12}", code) and row[-2].isdigit() and int(row[-2]) <= distance:
            rows.append({"zinc_id": code, "smiles": smiles, "distance": int(row[-2]),
                         "collection": "SmallWorld all-ZINC"})
    return records("UCSF SmallWorld", rows[:limit], status="complete", result_cap=limit)


@api.register({"smiles": string("One public compound SMILES.", 300),
               "distance": integer(0, 3, "Maximum search distance. Defaults to zero for an exact match."),
               "collection": choice("auto", "zinc22", "smallworld"),
               "limit": integer(1, 10, "First results to return. Defaults to 5.")}, ["smiles"])
def search_smiles(args):
    """Search ZINC by SMILES. Auto checks CartBlanche22, then tries the independent all-ZINC SmallWorld index only if ZINC22 has no hits. Results name the actual collection."""
    term, distance = args["smiles"], args.get("distance", 0)
    require(re.fullmatch(r"[A-Za-z0-9@+()=#.\[\]*%:/\\-]+", term), "Expected one SMILES string.")
    collection = args.get("collection", "auto")
    if collection != "smallworld":
        response = submit("smiles", {"smiles": term, "dist": distance, "adist": distance, "database": "zinc22"}, args)
        if response["status"] != "complete" or response["records"] or collection == "zinc22":
            return response
    outcome = smallworld(term, distance, args.get("limit", 5))
    if collection == "auto":
        outcome["note"] = "CartBlanche22 returned no ZINC22 hits. Matches are from SmallWorld's all-ZINC index."
    return outcome


TOOLS = api.tools
invoke = api.invoke

if __name__ == "__main__":
    serve("zinc", TOOLS, invoke, "0.1.0")
