#!/usr/bin/env python3
"""Check JSON-LD and Croissant root metadata; report stock-reader compatibility.

mlcroissant 1.1.0 may select an isBasedOn Dataset instead of the document root.
A root projection is therefore validated separately, without claiming that the
unmodified document passed the stock reader. No records or payloads are fetched.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path

import mlcroissant as mlc
from rdflib import Graph, URIRef
from rdflib.namespace import RDF


def validate(path):
    document = json.loads(path.read_text())
    result = {"file": str(path), "expected_name": document["name"]}
    try:
        dataset = mlc.Dataset(str(path))
        result["stock_reader"] = {
            "loaded": True,
            "name": dataset.metadata.name,
            "root_correct": dataset.metadata.name == document["name"],
            "recordset_count_correct": len(dataset.metadata.record_sets) == len(document.get("recordSet", [])),
        }
    except Exception as error:
        result["stock_reader"] = {"loaded": False, "root_correct": False, "error": str(error)}
    try:
        graph = Graph().parse(data=json.dumps(document), format="json-ld")
        if (URIRef(document["@id"]), RDF.type, URIRef("https://schema.org/Dataset")) not in graph:
            raise ValueError("The JSON root does not identify a schema.org/Dataset")
        result["full_jsonld_graph"] = "passed"
        projection = deepcopy(document)
        projection.pop("isBasedOn", None)
        dataset = mlc.Dataset(jsonld=projection)
        if dataset.metadata.name != document["name"]:
            raise ValueError("The root projection loaded a different dataset")
        if len(dataset.metadata.record_sets) != len(document.get("recordSet", [])):
            raise ValueError("The root projection lost recordsets")
        result["root_projection"] = "passed"
    except Exception as error:
        result["root_projection"] = "failed"
        result["error"] = str(error)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=Path("examples"))
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--require-stock-reader", action="store_true",
                        help="Also fail if the unmodified document loads incorrectly in mlcroissant")
    args = parser.parse_args()
    results = [validate(path) for path in sorted(args.directory.rglob("*.jsonld"))]
    if not results:
        parser.error("No JSON-LD documents found")
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(results, indent=2) + "\n")
    failures = sum(item["root_projection"] != "passed" for item in results)
    incompatible = sum(not item["stock_reader"].get("root_correct") or
                       not item["stock_reader"].get("recordset_count_correct") for item in results)
    print(f"Checked {len(results)} documents: {failures} graph/root-projection failures; "
          f"{incompatible} stock-reader compatibility problems. See {args.report}.")
    raise SystemExit(bool(failures or (args.require_stock_reader and incompatible)))
