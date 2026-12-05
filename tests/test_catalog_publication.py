import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from publish_catalog import build_catalog, catalog_is_current, load_index, validate_bundle


def valid_document(path):
    document = json.loads(path.read_text())
    return {"file": str(path), "expected_name": document["name"],
            "full_jsonld_graph": "passed", "root_projection": "passed",
            "stock_reader": {"root_correct": True, "recordset_count_correct": True}}


class CatalogPublicationTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.output = self.root / "catalog"
        self.db = self.root / "snapshot.sqlite"
        with sqlite3.connect(self.db) as conn:
            conn.execute("CREATE TABLE snapshot_meta (key TEXT, value TEXT)")
            conn.execute("INSERT INTO snapshot_meta VALUES ('schema_version','9')")
            conn.execute("CREATE TABLE wordpress_records (source TEXT, id INTEGER, slug TEXT, short_title TEXT, doi TEXT, title TEXT, link TEXT, date_updated TEXT, hidden INTEGER, normalized_json TEXT, raw_json TEXT)")
        self.add_dataset(1, "First")
        self.add_dataset(2, "Hidden", hidden=1)

    def add_dataset(self, identifier, title, hidden=0, slug=None):
        with sqlite3.connect(self.db) as conn:
            conn.execute("INSERT INTO wordpress_records VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
                "collections", identifier, slug or title.lower(), title, f"10.1234/{identifier}", title,
                f"https://www.cancerimagingarchive.net/collection/{title.lower()}/", "2026-12-02", hidden, "{}", "{}"))

    def bundle(self, fingerprint="a"):
        return {"artifact": "tcia_metadata_v2_bundle", "schema_version": 3,
                "release_channel": "stable", "release_tag": "tcia-metadata-v2-latest",
                "release_fingerprint": fingerprint * 64, "generated_at_utc": "2026-12-02T00:00:00+00:00",
                "components": {"snapshot": {"database_asset": "tcia_snapshot.sqlite.gz", "schema_version": 9,
                    "release_fingerprint": "b" * 64, "gzip_sha256": "c" * 64,
                    "sqlite_sha256": hashlib.sha256(self.db.read_bytes()).hexdigest()}}}

    def publish(self, **kwargs):
        return build_catalog(self.db, self.bundle(), self.output, validator=valid_document, **kwargs)

    def test_only_visible_datasets_have_current_files_and_real_metadata_urls(self):
        manifest = self.publish()
        self.assertEqual(manifest["dataset_count"], 1)
        self.assertEqual([item["short_title"] for item in load_index(self.output)], ["First"])
        self.assertFalse((self.output / "collections/hidden").exists())
        document = json.loads((self.output / "collections/first/croissant.jsonld").read_text())
        metadata = document["subjectOf"][-1]
        self.assertEqual(metadata["url"], "https://raw.githubusercontent.com/kirbyju/tcia-croissant-odrl/main/catalog/collections/first/croissant.jsonld")
        self.assertEqual(document["url"], "https://www.cancerimagingarchive.net/collection/first/")
        self.assertNotIn("datePublished", document)
        self.assertNotIn(str(self.root), (self.output / "tcia_croissant_manifest.json").read_text())

    def test_publication_date_comes_from_tcia_version_history(self):
        self.add_dataset(3, "MissingVersionDate")
        with sqlite3.connect(self.db) as conn:
            conn.executescript("""
                CREATE TABLE agent_dataset_v1_releases (source TEXT, id INTEGER, v1_release_date TEXT);
                INSERT INTO agent_dataset_v1_releases VALUES
                    ('collections', 1, '2015-09-14'), ('analysis-results', 1, '2020-06-01'),
                    ('collections', 3, '');
                CREATE TABLE datacite_dois (doi TEXT, tcia_short_name TEXT, title TEXT, publisher TEXT,
                    publication_year TEXT, version TEXT, created TEXT, url TEXT, normalized_json TEXT);
                INSERT INTO datacite_dois VALUES
                    ('10.1234/1', 'First', 'First', 'TCIA', '2016', '2', '2016-01-24T00:00:00Z', '', '{}'),
                    ('10.1234/3', 'MissingVersionDate', 'MissingVersionDate', 'TCIA', '2016', '2', '2016-01-24T00:00:00Z', '', '{}');
            """)
        self.publish()
        first = json.loads((self.output / "collections/first/croissant.jsonld").read_text())
        missing = json.loads((self.output / "collections/missingversiondate/croissant.jsonld").read_text())
        self.assertEqual(first["datePublished"], "2015-09-14")
        self.assertEqual(first["dateModified"], "2026-12-02")
        self.assertIn("2016", first["citeAs"])
        self.assertNotIn("datePublished", missing)

    def test_unchanged_source_and_hashes_are_a_no_op_but_damage_is_detected(self):
        self.publish()
        self.assertTrue(catalog_is_current(self.output, self.bundle()))
        (self.output / "collections/first/croissant.jsonld").write_text("corrupt")
        self.assertFalse(catalog_is_current(self.output, self.bundle()))
        self.publish()
        (self.output / "stale.jsonld").write_text("stale")
        self.assertFalse(catalog_is_current(self.output, self.bundle()))
        self.publish()
        self.assertFalse((self.output / "stale.jsonld").exists())

    def test_updates_renames_and_withdrawals_replace_the_complete_current_tree(self):
        self.publish()
        self.add_dataset(3, "New")
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE wordpress_records SET slug='renamed', title='Updated title' WHERE id=1")
        self.publish()
        self.assertFalse((self.output / "collections/first").exists())
        self.assertTrue((self.output / "collections/renamed/croissant.jsonld").exists())
        changes = json.loads((self.output / "changes.json").read_text())
        self.assertEqual(len(changes["added"]), 1)
        self.assertEqual(len(changes["updated"]), 1)
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE wordpress_records SET hidden=1 WHERE id=1")
            conn.execute("DELETE FROM wordpress_records WHERE id=3")
        manifest = self.publish()
        self.assertEqual(manifest["dataset_count"], 0)
        self.assertEqual(load_index(self.output), [])
        self.assertFalse(list(self.output.rglob('*.jsonld')))
        self.assertEqual(len(json.loads((self.output / "changes.json").read_text())["withdrawn"]), 2)

    def test_invalid_snapshot_or_generated_document_does_not_replace_current_catalog(self):
        self.publish()
        original = (self.output / "tcia_croissant_manifest.json").read_bytes()
        bad = self.bundle()
        bad["components"]["snapshot"]["sqlite_sha256"] = "d" * 64
        with self.assertRaisesRegex(ValueError, "checksum"):
            build_catalog(self.db, bad, self.output, validator=valid_document)
        def invalid(path):
            return dict(valid_document(path), root_projection="failed")
        with self.assertRaisesRegex(ValueError, "validation failed"):
            build_catalog(self.db, self.bundle(), self.output, validator=invalid)
        self.assertEqual((self.output / "tcia_croissant_manifest.json").read_bytes(), original)

    def test_release_change_before_publication_preserves_current_generation(self):
        self.publish()
        original = (self.output / "tcia_croissant_manifest.json").read_bytes()
        def changed():
            raise ValueError("Stable release changed")
        with self.assertRaisesRegex(ValueError, "release changed"):
            self.publish(before_publish=changed)
        self.assertEqual((self.output / "tcia_croissant_manifest.json").read_bytes(), original)

    def test_duplicate_paths_and_nonstable_contracts_fail_closed(self):
        self.add_dataset(3, "Duplicate", slug="first")
        with self.assertRaisesRegex(ValueError, "Duplicate dataset publication path"):
            self.publish()
        self.assertFalse(self.output.exists())
        for field, value in [("release_channel", "preview"), ("release_fingerprint", "invalid")]:
            bundle = self.bundle()
            bundle[field] = value
            with self.assertRaises(ValueError):
                validate_bundle(bundle)
