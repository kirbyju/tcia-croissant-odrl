"""Resolve source identities against visible snapshot Collections, without I/O."""
from __future__ import annotations

import json
import re
from urllib.parse import urlsplit


def text(value):
    return str(value).strip() if value not in (None, False) else ""


def doi_key(value):
    value = text(value)
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", value, flags=re.I)
    return value if re.fullmatch(r"10\.\d{4,9}/\S+", value) else ""


def name_key(value):
    return re.sub(r"[\W_]+", "-", text(value).casefold()).strip("-")


def page_key(value):
    try:
        parsed = urlsplit(text(value))
        if parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username:
            return ""
        return parsed.hostname.lower().removeprefix("www.") + parsed.path.rstrip("/").casefold()
    except ValueError:
        return ""


class CollectionResolver:
    def __init__(self, rows):
        self.records = []
        self.names = {}
        self.normalized_names = {}
        self.dois = {}
        self.pages = {}
        for source_row in rows:
            row = dict(source_row)
            if row.get("source") != "collections" or row.get("hidden"):
                continue
            normalized = row.get("normalized_json") or {}
            if isinstance(normalized, str):
                try:
                    normalized = json.loads(normalized)
                except (json.JSONDecodeError, TypeError):
                    normalized = {}
            if not isinstance(normalized, dict):
                normalized = {}
            record = {
                "name": text(row.get("short_title") or normalized.get("short_title")),
                "doi": doi_key(row.get("doi") or normalized.get("doi")),
                "url": text(row.get("link") or normalized.get("link")),
                "source_record": f"collections:{row['id']}",
            }
            if not record["name"]:
                continue
            index = len(self.records)
            self.records.append(record)
            for label in (record["name"], row.get("title"), row.get("slug")):
                self._add(self.names, text(label).casefold(), index)
                self._add(self.normalized_names, name_key(label), index)
            self._add(self.dois, record["doi"].casefold(), index)
            self._add(self.pages, page_key(record["url"]), index)

    @staticmethod
    def _add(index, key, value):
        if key:
            index.setdefault(key, set()).add(value)

    def resolve(self, item):
        result = dict(item)
        groups = []
        # Explicit identifiers must resolve; never replace an unknown DOI/page
        # with a name guess. Intersect all matching evidence to catch conflicts.
        doi = text(item.get("doi"))
        if doi:
            candidates = self.dois.get(doi_key(doi).casefold(), set())
            if not candidates:
                return dict(result, resolution="Unmatched source DOI")
            groups.append(candidates)
        page = text(item.get("url"))
        if page:
            page_doi = doi_key(page)
            candidates = self.dois.get(page_doi.casefold(), set()) if page_doi else self.pages.get(page_key(page), set())
            if not candidates:
                return dict(result, resolution="Unmatched source URL")
            groups.append(candidates)
        for label in (item.get("short_title"), item.get("name")):
            if label:
                candidates = self.names.get(text(label).casefold()) or self.normalized_names.get(name_key(label))
                if candidates:
                    groups.append(candidates)
        if not groups:
            return dict(result, resolution="Unmatched source collection")
        candidates = set.intersection(*groups)
        if not candidates:
            return dict(result, resolution="Conflicting source identifiers")
        if len(candidates) != 1:
            return dict(result, resolution="Ambiguous source collection")
        record = self.records[next(iter(candidates))]
        if result["name"] != record["name"]:
            result["original_name"] = result["name"]
        result.update(record, resolution="Matched visible snapshot Collection")
        return result


def resolve_collections(items, summary_items, resolver):
    resolved = [resolver.resolve(item) for item in items]
    # The structured relationship supplies membership; prose may enrich only
    # those same sources with counts, never introduce additional sources.
    summary_counts = {}
    for item in summary_items:
        match = resolver.resolve(item)
        key = match.get("source_record")
        if key and item.get("series_count") is not None:
            summary_counts.setdefault(key, set()).add(item["series_count"])
    output = []
    seen = set()
    for item in resolved:
        key = item.get("source_record") or (text(item.get("name")).casefold(), item.get("url", ""), item.get("doi", ""))
        if key in seen:
            continue
        seen.add(key)
        counts = summary_counts.get(item.get("source_record"), set())
        if len(counts) > 1:
            item.pop("series_count", None)
            item["count_conflicts"] = sorted(counts)
        if len(counts) == 1 and "series_count" not in item:
            item["series_count"] = next(iter(counts))
            item["count_inference"] = "Parsed from analysis-result summary text"
        output.append(item)
    return output
