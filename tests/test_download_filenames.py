import sys
import sqlite3
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from generate_tcia_croissant import file_name_from_url, file_object, normalize_download, recordset, load_download_titles, build_document


class DownloadFilenameTest(unittest.TestCase):
    def test_patient_mapping_uses_wordpress_filename_and_keeps_display_title(self):
        filename = "Pseudo-PHI-DICOM-Dataset-patid_crosswalk-1-1-1.csv"
        download = normalize_download({"id": 55840, "title": "Patient Mapping", "download_url":
            "https://www.cancerimagingarchive.net/wp-content/uploads/" + filename}, 0)
        file = file_object(download, "file-55840", "fallback")
        self.assertEqual(file["name"], filename)
        self.assertEqual(file["encodingFormat"], ["text/csv"])
        self.assertEqual(file["description"], "Patient Mapping")
        self.assertEqual(recordset(download, "download-55840", "file-55840", "Pseudo-PHI")["name"], "Patient Mapping")
        properties = {item["name"]: item["value"] for item in file["additionalProperty"]}
        self.assertEqual(properties["TCIA download title"], "Patient Mapping")

    def test_url_decoding_does_not_introduce_paths_or_query_strings(self):
        self.assertEqual(file_name_from_url("https://example.org/files/My%20table.csv?download=1", "fallback"), "My table.csv")
        self.assertEqual(file_name_from_url("https://example.org/files/a%2Fb.csv", "fallback"), "b.csv")
        self.assertEqual(file_name_from_url("https://example.org/files/%2E%2E", "fallback"), "fallback")
        self.assertEqual(file_name_from_url("https://example.org/files/", "fallback"), "fallback")
        self.assertEqual(file_name_from_url("", "fallback"), "fallback")

    def test_structured_download_labels_are_scoped_to_the_parent_dataset(self):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE agent_current_downloads (parent_source TEXT,parent_id TEXT,download_id TEXT,download_title TEXT,hidden INTEGER)")
        conn.execute("INSERT INTO agent_current_downloads VALUES ('collections','1','55840','Patient Mapping',0)")
        conn.execute("INSERT INTO agent_current_downloads VALUES ('collections','2','55840','Other dataset label',0)")
        url = "https://www.cancerimagingarchive.net/wp-content/uploads/Pseudo-PHI-DICOM-Dataset-patid_crosswalk-1-1-1.csv"
        row = dict(source="collections", id=1, short_title="Example", title="Example", doi="10.1234/example",
                   link="https://www.cancerimagingarchive.net/collection/example/", date_updated="2026-12-02", schema_version="9",
                   normalized_json="{}", raw_json=json.dumps({"collection_downloads":[{"id":55840,"download url":url}]}))
        document, _ = build_document(row, {}, download_titles=load_download_titles(conn))
        self.assertEqual(document["name"], "Example")
        self.assertEqual(document["recordSet"][0]["name"], "Patient Mapping")
        self.assertEqual(document["distribution"][0]["name"], url.rsplit("/",1)[-1])
