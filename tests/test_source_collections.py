import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from generate_tcia_croissant import dataset_source_collections, generate, source_collection_refs, snapshot_source_references
from source_collections import CollectionResolver


def collection(name="ACRIN-HNSCC-FDG-PET-CT", **values):
    row = dict(source="collections", id=1, hidden=0, short_title=name,
               title="Source Collection", doi="10.7937/K9/TCIA.2016.JQEJZZNG",
               link=f"https://www.cancerimagingarchive.net/collection/{name.lower()}/", slug=name.lower())
    row.update(values)
    return row


class SourceCollectionTest(unittest.TestCase):
    def setUp(self):
        self.resolver = CollectionResolver([collection()])

    def resolve(self, normalized=None, raw=None, resolver=None):
        return dataset_source_collections(normalized or {}, raw or {}, resolver or self.resolver)

    def test_saros_summary_name_is_canonical_with_doi_url_and_count(self):
        doc = json.loads((ROOT / "examples/saros.analysis-result-nifti-derived.croissant.jsonld").read_text())
        items = self.resolve({"summary": doc["description"]})
        item = next(x for x in items if x["name"] == "ACRIN-HNSCC-FDG-PET-CT")
        self.assertEqual(item["original_name"], "ACRIN-HNSCC-FDG-PET/CT")
        self.assertEqual(item["series_count"], 48)
        self.assertEqual(item["inference"], "Parsed from analysis-result summary text")
        ref = source_collection_refs([item])[0]
        self.assertEqual(ref["@id"], "https://doi.org/10.7937/K9/TCIA.2016.JQEJZZNG")
        self.assertEqual(ref["identifier"], ref["@id"])
        self.assertEqual(ref["url"], collection()["link"])
        self.assertEqual(ref["alternateName"], "ACRIN-HNSCC-FDG-PET/CT")
        unknown = next(x for x in items if x["name"] == "CPTAC-CM")
        self.assertIn("Unmatched", unknown["resolution"])
        self.assertNotIn("@id", source_collection_refs([unknown])[0])

    def test_structured_membership_wins_and_summary_only_supplies_counts(self):
        items = self.resolve({"source_collections": ["ACRIN-HNSCC-FDG-PET-CT"],
                              "summary": "Following TCIA collections: ACRIN-HNSCC-FDG-PET/CT (48), Other (20)."},
                             {"collections": ["ACRIN-HNSCC-FDG-PET/CT"]})
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["series_count"], 48)
        self.assertIn("summary", items[0]["count_inference"])
        self.assertNotIn("inference", items[0])

    def test_explicit_doi_disambiguates_shared_title(self):
        resolver = CollectionResolver([collection(title="Shared"), collection("Other", id=2, title="Shared", doi="10.1234/other")])
        item = self.resolve({"source_collections": [{"title": "Shared", "doi": "doi:10.1234/other"}]}, resolver=resolver)[0]
        self.assertEqual(item["name"], "Other")
        self.assertEqual(item["doi"], "10.1234/other")

    def test_explicit_page_and_doi_identifier_are_supported(self):
        for identity in ({"url": collection()["link"]}, {"@id": "https://doi.org/10.7937/K9/TCIA.2016.JQEJZZNG"},
                         {"url": "https://doi.org/10.7937/K9/TCIA.2016.JQEJZZNG"}):
            with self.subTest(identity=identity):
                item = self.resolve({"source_collections": [dict(name="Display label", **identity)]})[0]
                self.assertEqual(item["name"], collection()["short_title"])

    def test_conflicting_identity_is_not_overwritten(self):
        resolver = CollectionResolver([collection(), collection("Other", id=2, doi="10.1234/other")])
        item = self.resolve({"source_collections": [{"name": collection()["short_title"], "doi": "10.1234/other"}]}, resolver=resolver)[0]
        self.assertEqual(item["resolution"], "Conflicting source identifiers")
        self.assertNotIn("@id", source_collection_refs([item])[0])

    def test_unknown_explicit_identity_does_not_fall_back_to_name(self):
        for identity in ({"doi": "10.1234/unknown"}, {"url": "https://example.org/unknown"}):
            with self.subTest(identity=identity):
                item = self.resolve({"source_collections": [dict(name=collection()["short_title"], **identity)]})[0]
                self.assertTrue(item["resolution"].startswith("Unmatched"))
                self.assertNotIn("source_record", item)

    def test_ambiguous_punctuation_match_stays_unresolved(self):
        resolver = CollectionResolver([collection("A-B"), collection("A B", id=2, doi="10.1234/second")])
        item = self.resolve({"source_collections": ["A/B"]}, resolver=resolver)[0]
        self.assertEqual(item["resolution"], "Ambiguous source collection")
        self.assertNotIn("@id", source_collection_refs([item])[0])

    def test_hidden_records_and_analysis_results_are_not_collection_matches(self):
        for row in (collection(hidden=1), collection(source="analysis-results")):
            with self.subTest(row=row):
                item = self.resolve({"source_collections": [row["short_title"]]}, resolver=CollectionResolver([row]))[0]
                self.assertEqual(item["resolution"], "Unmatched source collection")

    def test_missing_doi_does_not_create_a_doi_identifier(self):
        item = self.resolve({"source_collections": [collection()["short_title"]]}, resolver=CollectionResolver([collection(doi="")]))[0]
        ref = source_collection_refs([item])[0]
        self.assertEqual(ref["url"], collection()["link"])
        self.assertNotIn("@id", ref)
        self.assertNotIn("identifier", ref)

    def test_conflicting_prose_counts_are_not_added_to_structured_relationship(self):
        items = self.resolve({"source_collections": [collection()["short_title"]],
                              "summary": "Following TCIA collections: ACRIN-HNSCC-FDG-PET/CT (48), ACRIN-HNSCC-FDG-PET-CT (49)."})
        self.assertNotIn("series_count", items[0])

    def test_summary_count_conflicts_remain_explicit_after_alias_deduplication(self):
        item = self.resolve({"summary": "Following TCIA collections: ACRIN-HNSCC-FDG-PET/CT (48), ACRIN-HNSCC-FDG-PET-CT (49)."})[0]
        self.assertNotIn("series_count", item)
        self.assertEqual(item["count_conflicts"], [48, 49])

    def test_malformed_optional_normalized_json_keeps_structured_row_identity(self):
        for value in ("{bad JSON", "[]", "null"):
            with self.subTest(value=value):
                resolver = CollectionResolver([collection(normalized_json=value)])
                item = self.resolve({"source_collections": [collection()["short_title"]]}, resolver=resolver)[0]
                self.assertEqual(item["source_record"], "collections:1")

    def test_generation_uses_all_visible_collection_records_even_with_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            db = root / "snapshot.sqlite"
            with sqlite3.connect(db) as conn:
                conn.execute("CREATE TABLE snapshot_meta (key TEXT, value TEXT)")
                conn.execute("CREATE TABLE wordpress_records (source TEXT, id INTEGER, slug TEXT, short_title TEXT, doi TEXT, title TEXT, link TEXT, date_updated TEXT, hidden INTEGER, normalized_json TEXT, raw_json TEXT)")
                conn.execute("INSERT INTO wordpress_records VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
                    "analysis-results", 20, "a-result", "A-result", "10.1234/result", "Result", "https://www.cancerimagingarchive.net/analysis-result/a-result/", "2026-12-02", 0,
                    json.dumps({"source_collections": ["ACRIN-HNSCC-FDG-PET/CT"]}), "{}"))
                row = collection()
                conn.execute("INSERT INTO wordpress_records VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
                    row["source"], row["id"], row["slug"], row["short_title"], row["doi"], row["title"], row["link"], "2026-12-02", 0, "{}", "{}"))
            generate(db, root / "out", limit=1)
            result = json.loads((root / "out/analysis-results/a-result/croissant.jsonld").read_text())
            self.assertEqual(result["isBasedOn"][0]["@id"], "https://doi.org/10.7937/K9/TCIA.2016.JQEJZZNG")
            self.assertEqual(result["isBasedOn"][0]["name"], row["short_title"])
            self.assertEqual(snapshot_source_references(db, "A-result"), result["isBasedOn"])


if __name__ == "__main__":
    unittest.main()
