#!/usr/bin/env python3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import hashlib
import re
from literature_mcp import (Catalog, Client, PAGE, SEARCH, accession, clean, choice, page, page_info, page_number,
                            pick, records, require, serve, string)

api = Catalog()
rfam = Client("rfam.org", interval=3.1, timeout=34, max_bytes=9*1024*1024)
central = Client("rnacentral.org", interval=0.7, timeout=30, max_bytes=3*1024*1024)
FAMILY = string("Rfam family accession such as RF00360.", 7)
JSON = {"content-type": "application/json"}


def family_id(value):
    return accession(value, r"RF\d{5}", "RF00360")


@api.register(SEARCH, ["query"])
def search_families(args):
    """Search Rfam by keyword for non-coding RNA families and their seed and full member counts."""
    result = rfam.get("/search/keyword", params={**JSON, "query": args["query"]})
    rows = [pick(row, "acc id description type num_seed num_full") for row in result["results"]]
    return page("Rfam", rows, args)


@api.register({"identifier": string("Rfam accession or mnemonic, e.g. RF00005 or tRNA.")}, ["identifier"])
def family_record(args):
    """Resolve either a family accession or mnemonic to both identifiers, descriptions, release and clan metadata."""
    key = args["identifier"]
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", key), "Expected a family accession or mnemonic.")
    if re.fullmatch(r"RF\d{5}", key, re.I):
        key = key.upper()
    data = rfam.get("/family/" + key, params=JSON)["rfam"]
    row = pick(data, "acc id description release clan")
    row.update(pick(data.get("curation") or {}, "type structure_source num_seed num_full num_species"))
    row["comment"] = clean(data.get("comment"), 1200)
    row["link"] = "https://rfam.org/family/" + family_id(data["acc"])
    return records("Rfam", [row])


def seed_rows(data):
    require(data.startswith("# STOCKHOLM"), "Expected a Stockholm alignment.")
    rows = {}
    for line in data.splitlines():
        if not line or line.startswith(("#", "//")):
            continue
        fields = line.split()
        if len(fields) == 2:
            key, columns = fields
            rows[key] = rows.get(key, 0) + len(columns)
    return [{"member": key, "alignment_columns": width} for key, width in rows.items()]


@api.register({"accession": FAMILY, "view": choice("seed", "model", "tree", "regions", "structures"),
               "output": choice("summary", "source", description="Use source for original seed, model or tree text."),
               **PAGE},
              ["accession", "view"])
def family_archive(args):
    """Inspect an Rfam archive. Get seed membership, covariance model metadata, tree statistics, mapped sequence regions or PDB cross-references. Each view links to the original file. For seed, model and tree, output=source pages through the archive text in 3,000-character chunks."""
    key, view = family_id(args["accession"]), args["view"]
    suffix = {"seed": "alignment", "model": "cm", "tree": "tree", "regions": "regions", "structures": "structures"}[view]
    path = f"/family/{key}/{suffix}"
    original = args.get("output", "summary") == "source"
    require(not original or view in ("seed", "model", "tree"), "Use source with seed, model or tree.")
    if view == "structures":
        data = rfam.get(path, params=JSON)["mapping"]
        rows = [pick(v, "rfam_acc pdb_id chain pdb_start pdb_end cm_start cm_end resolution method") for v in data]
        path += "?content-type=application/json"
    else:
        if view != "model":
            path += "?content-type=text/plain"
        text = rfam.get(path, text=True)
        if view == "seed":
            rows = seed_rows(text)
        elif view == "model":
            header = {}
            for line in text.splitlines()[:100]:
                field, _, value = line.partition(" ")
                if field in ("ACC", "NAME", "DESC", "STATES", "NODES", "CLEN", "ALPH", "DATE", "NSEQ"):
                    header[field] = clean(value, 240)
            require(header.get("ACC") == key, "No matching model header.")
            rows = [header]
        elif view == "tree":
            require(text.strip().endswith(";"), "Expected a Newick tree.")
            rows = [{"format": "Newick", "leaves": text.count(",") + 1, "bytes": len(text.encode())}]
            if len(text) <= 5000:
                rows[0]["tree"] = text.strip()
        else:
            rows = []
            for line in text.splitlines():
                if line and not line.startswith("#"):
                    data = line.split("\t")
                    if len(data) >= 7:
                        rows.append(dict(zip(("accession", "score", "start", "end", "description", "species", "taxon"),
                                             data[:7])))
    if original:
        chunks = [{"character_offset": i, "text": text[i:i + 3000]} for i in range(0, len(text), 3000)]
        return page("Rfam", chunks, {"limit": 1, **args}, family=key, file="https://rfam.org" + path,
                    format={"seed": "Stockholm", "model": "Infernal CM", "tree": "Newick"}[view])
    return page("Rfam", rows, args, family=key, file="https://rfam.org" + path)


@api.register({"identifier": string("Public RNAcentral ID (URS...) or an exact RNA/DNA sequence, up to 4,000 bases.", 4000),
               **PAGE}, ["identifier"])
def search_sequence(args):
    """Find existing Rfam annotations via RNAcentral by URS ID or exact indexed sequence. Only the catalog checksum is sent for a sequence. This does not run a new alignment or find approximate matches."""
    value = args["identifier"].strip().upper()
    if value.startswith("URS"):
        key = accession(value, r"URS[A-F0-9]{10}", "URS0000000001")
    else:
        value = value.replace(" ", "").replace("U", "T")
        require(re.fullmatch(r"[ACGTN]{10,4000}", value), "Use an RNAcentral URS ID or a single sequence.")
        # RNAcentral indexes uppercase DNA with MD5. Verify the exact string after lookup.
        checksum = hashlib.md5(value.encode("ascii"), usedforsecurity=False).hexdigest()
        matches = central.get("/api/v1/rna/", params={"md5": checksum})["results"]
        match = next((row for row in matches if row["sequence"].upper().replace("U", "T") == value), None)
        if not match:
            return records("RNAcentral", [], indexed=False)
        key = accession(match["rnacentral_id"], r"URS[A-F0-9]{10}", "URS0000000001")
    number, size = page_number(args, 1)
    data = central.get(f"/api/v1/rna/{key}/rfam-hits/", params={"page": number, "page_size": size})
    rows = []
    for hit in data["results"][:size]:
        row = pick(hit, "sequence_start sequence_stop sequence_completeness")
        row["family"] = pick(hit["rfam_model"], "rfam_model_id short_name long_name rna_type is_suppressed")
        rows.append(row)
    return records("RNAcentral Rfam annotations", rows, rnacentral_id=key,
                   **page_info((number-1)*size, size, data["count"]))


TOOLS = api.tools
invoke = api.invoke

if __name__ == "__main__":
    serve("rna", TOOLS, invoke, "0.1.0")
