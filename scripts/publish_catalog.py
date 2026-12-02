#!/usr/bin/env python3
"""Publish a complete current Croissant catalog from a verified stable snapshot.

Only the current catalog tree is replaced. Git history retains earlier public
metadata generations. Hidden records are excluded from publication. Imaging
payloads and credentials are never inputs to this publication job.
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import subprocess
import tempfile
import urllib.request

from generate_tcia_croissant import generate, json_bytes, clean_text, parse_json

RELEASE_BASE = "https://github.com/kirbyju/tcia-query-skill/releases/download/tcia-metadata-v2-latest"
BUNDLE_URL = RELEASE_BASE + "/tcia_metadata_v2_bundle_manifest.json"
CATALOG_BASE = "https://raw.githubusercontent.com/kirbyju/tcia-croissant-odrl/main/catalog"
MANIFEST = "tcia_croissant_manifest.json"
INDEX = "tcia_croissant_index.json"
ROOT = Path(__file__).resolve().parents[1]
SOURCE_FILES = ["scripts/generate_tcia_croissant.py", "scripts/source_collections.py",
                "scripts/fair_metadata.py", "scripts/validate_croissant.py",
                "scripts/publish_catalog.py", "requirements.txt"]


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def generator_sources():
    return {name: sha256(ROOT / name) for name in SOURCE_FILES}


def validate_bundle(bundle):
    if (bundle.get("artifact") != "tcia_metadata_v2_bundle" or bundle.get("schema_version") != 3
            or bundle.get("release_channel") != "stable" or bundle.get("release_tag") != "tcia-metadata-v2-latest"):
        raise ValueError("Expected the validated stable metadata bundle contract")
    snapshot = bundle["components"]["snapshot"]
    if snapshot.get("database_asset") != "tcia_snapshot.sqlite.gz" or snapshot.get("schema_version") != 9:
        raise ValueError("Unsupported snapshot artifact or schema")
    for value in [bundle.get("release_fingerprint"), snapshot.get("release_fingerprint"),
                  snapshot.get("gzip_sha256"), snapshot.get("sqlite_sha256")]:
        if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
            raise ValueError("Missing or invalid release fingerprint/checksum")
    dt.datetime.fromisoformat(bundle["generated_at_utc"].replace("Z", "+00:00"))
    return snapshot


def fetch_bundle():
    with urllib.request.urlopen(BUNDLE_URL, timeout=60) as response:
        body = response.read(1024 * 1024 + 1)
    if len(body) > 1024 * 1024:
        raise ValueError("Bundle manifest exceeds size limit")
    bundle = json.loads(body)
    validate_bundle(bundle)
    return bundle


def download_snapshot(bundle, directory):
    snapshot = validate_bundle(bundle)
    archive = directory / "tcia_snapshot.sqlite.gz"
    with urllib.request.urlopen(RELEASE_BASE + "/" + archive.name, timeout=120) as response, archive.open("wb") as stream:
        shutil.copyfileobj(response, stream)
    if sha256(archive) != snapshot["gzip_sha256"]:
        raise ValueError("Compressed snapshot checksum mismatch; release may have changed")
    database = directory / "tcia_snapshot.sqlite"
    with gzip.open(archive, "rb") as source, database.open("wb") as target:
        shutil.copyfileobj(source, target)
    if sha256(database) != snapshot["sqlite_sha256"]:
        raise ValueError("SQLite snapshot checksum mismatch")
    return database


def visible_identities(database, bundle):
    snapshot = validate_bundle(bundle)
    if sha256(database) != snapshot["sqlite_sha256"]:
        raise ValueError("SQLite snapshot checksum mismatch")
    with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as conn:
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Snapshot integrity check failed")
        if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("Snapshot foreign-key check failed")
        version = conn.execute("SELECT value FROM snapshot_meta WHERE key='schema_version'").fetchone()
        if version is None or int(json.loads(version[0])) != snapshot["schema_version"]:
            raise ValueError("Snapshot schema does not match the release contract")
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM wordpress_records WHERE source IN ('collections','analysis-results') AND hidden=0").fetchall()
    identities = {}
    for row in rows:
        normalized, raw = parse_json(row["normalized_json"], {}), parse_json(row["raw_json"], {})
        short_title = clean_text(row["short_title"] or normalized.get("short_title") or raw.get("collection_short_title") or raw.get("result_short_title"))
        identities[(row["source"], str(row["id"]))] = {
            "short_title": short_title,
            "title": clean_text(row["title"] or normalized.get("title") or raw.get("title") or short_title),
            "url": clean_text(row["link"] or normalized.get("link") or raw.get("link")),
        }
    if len(identities) != len(rows):
        raise ValueError("Duplicate source dataset identities")
    return identities


def load_index(directory):
    path = directory / INDEX
    return json.loads(path.read_text())["datasets"] if path.exists() else []


def catalog_is_current(directory, bundle, base_url=CATALOG_BASE):
    try:
        if directory.is_symlink() or not directory.is_dir():
            return False
        manifest = json.loads((directory / MANIFEST).read_text())
        if (manifest.get("artifact") != "tcia_croissant_access_catalog" or manifest.get("schema_version") != 1
                or manifest.get("dataset_count") != len(load_index(directory))):
            return False
        if (manifest["source_bundle_release_fingerprint"] != bundle["release_fingerprint"]
                or manifest["generator_sources"] != generator_sources()
                or manifest["metadata_base_url"] != base_url.rstrip("/")):
            return False
        expected = set(manifest["files"])
        actual = {str(path.relative_to(directory)) for path in directory.rglob("*") if path.is_file() and str(path.relative_to(directory)) != MANIFEST}
        if actual != expected:
            return False
        for name, digest in manifest["files"].items():
            relative = PurePosixPath(name)
            if relative.is_absolute() or ".." in relative.parts or sha256(directory / name) != digest:
                return False
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def dataset_key(item):
    return item["source"], str(item["wordpress_id"])


def changes_between(previous, current):
    old, new = {dataset_key(item): item for item in previous}, {dataset_key(item): item for item in current}
    brief = lambda item: {key: item[key] for key in ["source", "wordpress_id", "short_title", "path"]}
    return {
        "added": [brief(new[key]) for key in sorted(new.keys() - old.keys())],
        "withdrawn": [brief(old[key]) for key in sorted(old.keys() - new.keys())],
        "updated": [brief(new[key]) for key in sorted(new.keys() & old.keys())
                    if new[key]["sha256"] != old[key]["sha256"] or new[key]["path"] != old[key]["path"]],
    }


def validate_document(path):
    from validate_croissant import validate
    return validate(path)


def build_catalog(database, bundle, output, *, base_url=CATALOG_BASE, validator=validate_document, before_publish=None):
    identities = visible_identities(database, bundle)
    if output.is_symlink():
        raise ValueError("Catalog output must not be a symlink")
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    previous = load_index(output)
    with tempfile.TemporaryDirectory(prefix=".croissant-publication-", dir=output.parent) as temporary:
        temporary = Path(temporary)
        staging = temporary / "catalog"
        generate(database, staging, metadata_base_url=base_url, package_archive=False)
        index = json.loads((staging / INDEX).read_text())
        entries = index["datasets"]
        if {dataset_key(item) for item in entries} != set(identities) or len(entries) != len(identities):
            raise ValueError("Generated dataset set does not match visible snapshot records")
        validation = []
        for item in entries:
            path = staging / item["path"]
            if sha256(path) != item["sha256"]:
                raise ValueError("Generated output hash mismatch")
            document = json.loads(path.read_text())
            expected = identities[dataset_key(item)]
            if (document.get("name") != expected["title"] or document.get("alternateName") != expected["short_title"]
                    or document.get("url") != expected["url"]):
                raise ValueError(f"Generated dataset identity differs from the snapshot: {item['short_title']}")
            result = validator(path)
            if result.get("full_jsonld_graph") != "passed" or result.get("root_projection") != "passed":
                raise ValueError(f"Catalog validation failed for {item['short_title']}: {result.get('error', 'graph/root projection failed')}")
            # Do not publish ephemeral local staging paths in reports/errors.
            result = json.loads(json.dumps(result).replace(str(staging) + os.sep, ""))
            result["file"] = item["path"]
            validation.append(result)
        (staging / "validation.json").write_bytes(json_bytes(validation))
        changes = changes_between(previous, entries)
        (staging / "changes.json").write_bytes(json_bytes(changes))
        lines = ["# TCIA Croissant access-summary catalog", "",
                 f"{len(entries)} visible datasets from the published stable TCIA metadata snapshot.", "",
                 f"Source release: `{bundle['release_fingerprint']}` ({bundle['generated_at_utc']}).", "",
                 "[Machine-readable index](tcia_croissant_index.json) · [Manifest/checksums](tcia_croissant_manifest.json) · [Changes](changes.json) · [Validation](validation.json)", "",
                 "These files describe published datasets and download/access components, not complete per-file imaging inventories. Access and license requirements still apply. No imaging payloads are hosted here.", "",
                 "TDR reads the document root directly. The pinned mlcroissant reader can choose a referenced source Dataset instead of the main Dataset. Validation reports distinguish that stock-reader compatibility issue from JSON-LD graph and root-projection checks; this catalog does not claim universal reader compatibility.", "",
                 "The current tree is rebuilt as one generation. Withdrawn/hidden records and obsolete slug paths are removed from this tree and index; earlier public metadata remains in Git history.", "",
                 "| Dataset | Type | Croissant |", "| --- | --- | --- |"]
        lines.extend(f"| {item['short_title'].replace('|', '&#124;')} | {item['dataset_type']} | [JSON-LD]({item['path']}) |" for item in entries)
        (staging / "README.md").write_text("\n".join(lines) + "\n")
        manifest = {
            "artifact": "tcia_croissant_access_catalog", "schema_version": 1,
            "generated_at_utc": index["generated_at_utc"],
            "source_bundle_release_fingerprint": bundle["release_fingerprint"],
            "source_bundle_generated_at_utc": bundle["generated_at_utc"],
            "source_snapshot_sqlite_sha256": bundle["components"]["snapshot"]["sqlite_sha256"],
            "generator_sources": generator_sources(), "metadata_base_url": base_url.rstrip("/"),
            "dataset_count": len(entries), "download_recordset_count": index["download_recordset_count"],
            "changes": {key: len(value) for key, value in changes.items()},
            "validation": {"jsonld_graphs_passed": len(validation), "root_projections_passed": len(validation),
                           "stock_reader_compatibility_problems": sum(not item["stock_reader"].get("root_correct") or not item["stock_reader"].get("recordset_count_correct") for item in validation)},
            "files": {str(path.relative_to(staging)): sha256(path) for path in sorted(staging.rglob("*"))
                      if path.is_file() and str(path.relative_to(staging)) != MANIFEST},
        }
        (staging / MANIFEST).write_bytes(json_bytes(manifest))
        if before_publish:
            before_publish()
        backup = temporary / "previous"
        if output.exists():
            os.replace(output, backup)
        try:
            os.replace(staging, output)
        except BaseException:
            if backup.exists():
                os.replace(backup, output)
            raise
    return manifest


def write_outputs(path, **values):
    if path:
        with path.open("a") as stream:
            for key, value in values.items():
                stream.write(f"{key}={str(value).lower() if isinstance(value, bool) else value}\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "catalog")
    parser.add_argument("--check", action="store_true", help="Check only; no snapshot/dependency download or publication")
    parser.add_argument("--force", action="store_true", help="Rebuild even if the source and generator are unchanged")
    parser.add_argument("--github-output", type=Path)
    # Local pinned inputs support reproducible runs/tests; automation always uses
    # the fixed stable-release endpoint, not a repository_dispatch payload URL.
    parser.add_argument("--bundle-manifest", type=Path)
    parser.add_argument("--snapshot", type=Path)
    args = parser.parse_args()
    if bool(args.bundle_manifest) != bool(args.snapshot):
        parser.error("Supply both --bundle-manifest and --snapshot, or neither")
    bundle = json.loads(args.bundle_manifest.read_text()) if args.bundle_manifest else fetch_bundle()
    validate_bundle(bundle)
    needed = args.force or not catalog_is_current(args.output, bundle)
    write_outputs(args.github_output, needs_refresh=needed, fingerprint=bundle["release_fingerprint"])
    if args.check or not needed:
        print("Refresh required" if needed else "Catalog source, generator and output hashes are unchanged")
        write_outputs(args.github_output, changed=False)
        return 0
    def verify_release_unchanged():
        if not args.bundle_manifest and fetch_bundle()["release_fingerprint"] != bundle["release_fingerprint"]:
            raise ValueError("Stable snapshot changed while building; retry against the new release")
    with tempfile.TemporaryDirectory(prefix="croissant-snapshot-") as directory:
        database = args.snapshot or download_snapshot(bundle, Path(directory))
        manifest = build_catalog(database, bundle, args.output, before_publish=verify_release_unchanged)
    write_outputs(args.github_output, changed=True)
    print(f"Published {manifest['dataset_count']} visible datasets; changes: {manifest['changes']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
