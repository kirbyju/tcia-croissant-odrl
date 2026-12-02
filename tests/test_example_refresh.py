import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from refresh_examples import refresh
from generate_tcia_croissant import search_system


class ExampleRefreshTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.db = self.root / "snapshot.sqlite"
        with sqlite3.connect(self.db) as conn:
            conn.execute("CREATE TABLE snapshot_meta (key TEXT, value TEXT)")
            conn.execute("CREATE TABLE wordpress_records (source TEXT, id INTEGER, slug TEXT, short_title TEXT, doi TEXT, title TEXT, link TEXT, date_updated TEXT, hidden INTEGER, normalized_json TEXT, raw_json TEXT)")
            for source, identifier, title, normalized in [
                ("collections", 1, "Source-CT", {}),
                ("analysis-results", 2, "Result", {"source_collections": ["Source-CT"]}),
            ]:
                conn.execute("INSERT INTO wordpress_records VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
                    source, identifier, title.lower(), title, f"10.1234/{identifier}", title,
                    f"https://www.cancerimagingarchive.net/{source}/{title.lower()}/", "2026-12-02", 0, json.dumps(normalized), "{}"))
        self.examples = self.root / "examples"
        self.examples.mkdir()
        self.summary = self.examples / "result.jsonld"
        self.summary.write_text(json.dumps({"alternateName": "Result"}))
        self.pilot = self.examples / "recordset-manifests/analysis-results/result/croissant.jsonld"
        self.pilot.parent.mkdir(parents=True)
        self.inventory = self.pilot.parent / "original.csv"
        self.inventory.write_bytes(b"id\noriginal-row\n")
        self.pilot_doc = {"alternateName": "Result", "recordSet": [{"@id": "original-recordset"}],
                          "distribution": [{"contentUrl": "https://example.org/original.csv"}], "dateModified": "2024-01-01"}
        self.pilot.write_text(json.dumps(self.pilot_doc))
        self.pilot_summary = self.examples / "recordset-manifests/generation-summary.json"
        self.pilot_summary.write_text(json.dumps({"generated_at_utc": "2024-01-01", "files": {
            str(self.pilot.relative_to(self.pilot_summary.parent)): {"sha256": "old"},
            str(self.inventory.relative_to(self.pilot_summary.parent)): {"sha256": hashlib.sha256(self.inventory.read_bytes()).hexdigest()},
        }}))
        self.manifest = self.root / "bundle.json"
        self.manifest.write_text(json.dumps({"release_fingerprint": "test-release", "generated_at_utc": "2026-12-02", "components": {
            "snapshot": {"release_fingerprint": "test-snapshot", "sqlite_sha256": hashlib.sha256(self.db.read_bytes()).hexdigest()}}}))

    def test_refresh_updates_references_but_preserves_pilot_inventory_and_provenance(self):
        refresh(self.db, self.examples, self.manifest)
        summary = json.loads(self.summary.read_text())
        pilot = json.loads(self.pilot.read_text())
        self.assertEqual(pilot["isBasedOn"], summary["isBasedOn"])
        self.assertEqual(pilot["isBasedOn"][0]["@id"], "https://doi.org/10.1234/1")
        for key in ("recordSet", "distribution", "dateModified"):
            self.assertEqual(pilot[key], self.pilot_doc[key])
        self.assertEqual(self.inventory.read_bytes(), b"id\noriginal-row\n")
        provenance = json.loads(self.pilot_summary.read_text())
        self.assertEqual(provenance["generated_at_utc"], "2024-01-01")
        for name, metadata in provenance["files"].items():
            self.assertEqual(hashlib.sha256((self.pilot_summary.parent / name).read_bytes()).hexdigest(), metadata["sha256"])

    def test_mismatched_snapshot_hash_stops_before_replacing_examples(self):
        self.manifest.write_text(self.manifest.read_text().replace(hashlib.sha256(self.db.read_bytes()).hexdigest(), "wrong"))
        original = self.summary.read_bytes()
        with self.assertRaisesRegex(ValueError, "hash"):
            refresh(self.db, self.examples, self.manifest)
        self.assertEqual(self.summary.read_bytes(), original)

    def test_missing_visible_dataset_does_not_partially_replace_examples(self):
        (self.examples / "unknown.jsonld").write_text(json.dumps({"alternateName": "Missing"}))
        original = self.summary.read_bytes()
        with self.assertRaisesRegex(ValueError, "visible dataset"):
            refresh(self.db, self.examples, self.manifest)
        self.assertEqual(self.summary.read_bytes(), original)

    def test_current_idc_search_links_keep_the_specific_route_label(self):
        self.assertEqual(search_system({"search_url": "https://portal.imaging.datacommons.cancer.gov/explore/"}), "Imaging Data Commons (IDC)")
        self.assertEqual(search_system({"search_url": "https://general.datacommons.cancer.gov/"}), "General Commons")

    def test_checked_in_saros_references_and_refresh_hashes(self):
        examples = ROOT / "examples"
        summary = json.loads((examples / "saros.analysis-result-nifti-derived.croissant.jsonld").read_text())
        pilot = json.loads((examples / "recordset-manifests/analysis-results/saros/croissant.jsonld").read_text())
        references = [item for item in summary["isBasedOn"] if item.get("@type") == "Dataset"]
        self.assertEqual(pilot["isBasedOn"], references)
        self.assertEqual(len(references), 28)
        for source in references:
            self.assertTrue(source["@id"].startswith("https://doi.org/10."))
            self.assertTrue(source["url"].startswith("https://www.cancerimagingarchive.net/collection/"))
        provenance = json.loads((examples / "refresh-provenance.json").read_text())
        for name, metadata in provenance["files"].items():
            self.assertEqual(hashlib.sha256((examples / name).read_bytes()).hexdigest(), metadata["sha256"])
