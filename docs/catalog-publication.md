# Published Croissant access-summary catalog

The current public catalog is [`catalog/`](../catalog/README.md). Its
[machine-readable index](../catalog/tcia_croissant_index.json) lists every visible
Collection and Analysis Result in the validated stable TCIA snapshot used for
that generation. Each entry has a relative path, a direct raw GitHub metadata
URL, source WordPress record identity and output SHA-256. Dataset DOIs and TCIA
page URLs continue to identify the scientific datasets; metadata-document URLs
identify the actual GitHub-hosted JSON-LD files.

These are download/access summaries for TDR and metadata discovery. They do not
claim complete per-file imaging inventories or universal Croissant-reader
compatibility. The pinned `mlcroissant` reader can select a referenced Dataset
instead of the main JSON root. `validation.json` reports that behavior separately
from full JSON-LD graph parsing and root-projection validation. Publication
requires all graph/root-projection checks to pass. No payloads are transferred.

## Filenames and display labels

`cr:FileObject.name` is the filename from `contentUrl`, including its extension.
For example, the WordPress URL ending in
`Pseudo-PHI-DICOM-Dataset-patid_crosswalk-1-1-1.csv` produces that exact filename.
The descriptive title `Patient Mapping` remains the download RecordSet's name,
a fallback description, and the `TCIA download title` property. TDR can therefore
save a recognizable CSV while displaying the human label. No WordPress or
DataCite record has to be renamed. URL query strings do not become filenames,
and decoding a URL basename cannot introduce a filesystem path.

## Automated refresh

[Refresh Croissant catalog](../.github/workflows/refresh-croissant-catalog.yml)
runs hourly at minute 17 UTC, on relevant exporter/workflow changes on main,
when manually dispatched, or on `repository_dispatch` with event type
`validated-tcia-snapshot`. Scheduled runs make the refresh automatic without
requiring a cross-repository token or new secrets. The event hook is available
for an upstream dispatcher but is not required for the hourly check.

Every run reads the fixed published stable bundle manifest from
`kirbyju/tcia-query-skill`. Dispatch payloads cannot supply alternative download
URLs. If the release fingerprint, generator-source hashes and every current
output hash are unchanged, the job stops before installing validation tools or
downloading SQLite. Updating an exporter mapping also triggers a rebuild even
if the snapshot is unchanged. The manual `force_refresh` checkbox forces a
complete rebuild.

For a changed release the job:

1. Verifies the stable-release contract and supported schema versions.
2. Downloads the snapshot component; verifies compressed and SQLite SHA-256,
   SQLite integrity, foreign keys and snapshot schema.
3. Generates every visible dataset into a separate staging tree, detects path
   collisions and checks the output dataset identities against the snapshot.
4. Validates all JSON-LD graphs and Croissant root projections; records stock
   reader compatibility and output hashes. Checks that the stable release did
   not change during the build.
5. Replaces the entire current tree and commits it to main as one generation.
   New and changed records are recorded in `changes.json`. A hidden/deleted
   dataset disappears from both the current index and current files. A renamed
   slug loses its old path. Earlier public versions remain in Git history.

This follows published, validated metadata releases; a WordPress edit enters
the catalog after it appears in such a release, not immediately after editing
WordPress. Upstream promotion/QC establishes the source release; downstream
hash and structural checks do not independently recurate the original data.

Runs are serialized. Failures before publication leave the prior generation
intact and fail the Action; they do not publish a partial replacement. A failed
push caused by a concurrent main update is not forced: the next run retries on
current main. Consequently, a failed refresh also delays any withdrawal in that
release until a successful refresh; the failing Action must be investigated.
The workflow needs repository `contents: write` for its normal GITHUB_TOKEN;
it does not edit WordPress, DataCite, or snapshot source records.

## Run or inspect locally

```bash
python -m pip install -r requirements.txt
python scripts/publish_catalog.py --check
python scripts/publish_catalog.py
```

A pinned reproduction can supply both `--bundle-manifest` and `--snapshot`.
Their checksums still have to match. Generated source provenance and the complete
output hash inventory are in `catalog/tcia_croissant_manifest.json`. The current
catalog is exposed through raw GitHub URLs, with earlier immutable versions
accessible through commit URLs; GitHub Pages is not required.
