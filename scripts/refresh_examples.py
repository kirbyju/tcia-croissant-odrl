#!/usr/bin/env python3
"""Refresh public access examples and pilot source references from one snapshot.

Existing pilot inventories retain their original provenance; this does not fetch
or regenerate payload inventories or transfer data.
"""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from generate_tcia_croissant import generate, json_bytes


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def refresh(db, examples, bundle_manifest):
    bundle = json.loads(bundle_manifest.read_text())
    snapshot = bundle["components"]["snapshot"]
    database_hash = sha256(db)
    if database_hash != snapshot["sqlite_sha256"]:
        raise ValueError("Snapshot hash does not match the supplied release manifest")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parents[1], text=True).strip()
    outputs = {}
    with tempfile.TemporaryDirectory(prefix="croissant-refresh-") as directory:
        staging = Path(directory)
        generate(db, staging)
        index = json.loads((staging / "tcia_croissant_index.json").read_text())
        for existing in sorted(examples.glob("*.jsonld")):
            title = json.loads(existing.read_text())["alternateName"]
            matches = [item for item in index["datasets"] if item["short_title"].casefold() == title.casefold()]
            if len(matches) != 1:
                raise ValueError(f"Expected one visible dataset for {title}")
            outputs[existing] = (staging / matches[0]["path"]).read_bytes()
        # The pilot's CSV bytes, recordsets, access routes and dates remain as
        # originally generated. Only Collection identity references are refreshed.
        for existing in sorted((examples / "recordset-manifests").rglob("croissant.jsonld")):
            document = json.loads(existing.read_text())
            matches = [item for item in index["datasets"]
                       if item["short_title"].casefold() == document["alternateName"].casefold()]
            if len(matches) != 1:
                raise ValueError(f"Expected one visible dataset for {document['alternateName']}")
            item = matches[0]
            if item["dataset_type"] != "Analysis Result":
                continue
            fresh = json.loads((staging / item["path"]).read_text())
            refs = [ref for ref in fresh.get("isBasedOn", []) if ref.get("@type") == "Dataset"]
            if refs:
                document["isBasedOn"] = refs
            else:
                document.pop("isBasedOn", None)
            outputs[existing] = json_bytes(document)
    # Stage all mappings before replacing any checked-in documents.
    for path, body in outputs.items():
        path.write_bytes(body)
    evidence = {
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "generator_commit": revision,
        "generator_sources": {
            name: sha256(Path(__file__).parent / name)
            for name in ["generate_tcia_croissant.py", "source_collections.py", "fair_metadata.py", "refresh_examples.py"]
        },
        "source_bundle_release_fingerprint": bundle["release_fingerprint"],
        "source_bundle_generated_at_utc": bundle["generated_at_utc"],
        "source_snapshot_release_fingerprint": snapshot["release_fingerprint"],
        "source_snapshot_sqlite_sha256": database_hash,
        "scope": "Access-summary examples regenerated; pilot Dataset source references refreshed only. Pilot inventories and their original provenance retained.",
        "files": {str(path.relative_to(examples)): {"sha256": hashlib.sha256(body).hexdigest()}
                  for path, body in outputs.items()},
    }
    pilot_summary = examples / "recordset-manifests/generation-summary.json"
    if pilot_summary.exists():
        summary = json.loads(pilot_summary.read_text())
        summary["source_reference_refresh"] = {key: value for key, value in evidence.items() if key != "files"}
        for path, body in outputs.items():
            if path.is_relative_to(pilot_summary.parent):
                summary["files"][str(path.relative_to(pilot_summary.parent))]["sha256"] = hashlib.sha256(body).hexdigest()
        pilot_summary.write_bytes(json_bytes(summary))
    (examples / "refresh-provenance.json").write_bytes(json_bytes(evidence))
    return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--bundle-manifest", type=Path, required=True)
    parser.add_argument("--examples", type=Path, default=Path("examples"))
    args = parser.parse_args()
    evidence = refresh(args.db, args.examples, args.bundle_manifest)
    print(f"Refreshed {len(evidence['files'])} documents from {evidence['source_bundle_release_fingerprint']}")
