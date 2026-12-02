# TCIA Croissant Metadata Prototype

**Current implementation guidance:** Start with the
[TCIA Croissant implementation guide](docs/implementation-guide.md)
(updated November 12, 2026) for development tasks, TDR compatibility boundaries,
WordPress publication requirements, and the CMB-AML metadata example.

This repository is a small prototype for publishing TCIA dataset metadata as
Croissant JSON-LD while preserving TCIA's existing website, DOI, policy, and
download-tool workflows.

The repository demonstrates a recordset publication model with one Croissant
document per dataset and one human-readable CSV `FileObject` per WordPress
download recordset. Croissant formally defines the CSV fields, keys, access
conditions, and provenance; the CSV supplies the retrieval inventory and
detailed metadata.

## Current catalog

The [published catalog](catalog/README.md) contains access-summary Croissant
files for every visible dataset in its validated stable snapshot, with a
[machine-readable index](catalog/tcia_croissant_index.json) and
[source/output manifest](catalog/tcia_croissant_manifest.json). It is refreshed
hourly when the stable source release or generator changes, including updates
and withdrawals. See [publication and automation details](docs/catalog-publication.md).

FileObject names now retain the linked file's URL basename and extension;
human download labels remain in RecordSet names and metadata. This lets TDR
save a `Patient Mapping` attachment under its actual WordPress CSV filename.

## What Is Included

```text
docs/prototype-developer-notes.md
docs/website-integration-recommendations.md
docs/recordset-manifest-design.md
scripts/generate_tcia_croissant.py
scripts/generate_recordset_examples.py
examples/*.croissant.jsonld
examples/validation-summary.json
examples/recordset-manifests/**
requirements.txt
```

The example Croissant files are representative samples only. They cover public
DICOM series, controlled DRS objects, NIfTI segmentations and related tabular
data, and two digital pathology workflows.

The files under `examples/recordset-manifests/` cover 4D-Lung,
HNSCC-mIF-mIHC-comparison, CMB-AML, and SAROS. Each dataset has one Croissant
document whose RecordSets source their rows from route-specific CSV files. See
[the recordset design note](docs/recordset-manifest-design.md) for the proposed
WordPress and Data Retriever contract.

## Recommended Mental Model

```text
DataCite identifies and cites the dataset.
Schema.org makes the dataset understandable on the web.
Croissant packages the dataset metadata for machine use and validation.
ODRL expresses usage policy details that are more complex than a license URL.
```

The same TCIA source metadata should generate all of these standards views.
Avoid maintaining separate hand-authored facts in WordPress, DataCite,
Croissant, and ODRL.

## Download Rows Versus Payloads

TCIA download rows can point to different kinds of linked artifacts:

| Helper metadata | Prototype role | Meaning |
| --- | --- | --- |
| no Data Retriever or Aspera requirement | `data file` | The linked URL is treated as the downloadable artifact itself. |
| requires TCIA Data Retriever | `manifest` | The linked URL is an application handoff/inventory, not the payload. |
| requires Aspera/Faspex | `transfer package` | The linked URL is a transfer workflow handoff. |

This role is based on TCIA's download-requirements helper metadata, not file
extension. CSV files can be either ordinary data files or Data Retriever
manifests.

Many TCIA rows also have a separate search or browse button. The prototype keeps
that distinct from the download artifact:

- `download_url` / `contentUrl` is the downloadable file, manifest, or transfer
  handoff.
- `search_url` is the web interface used to inspect, search, or preview the
  row before downloading.
- `search_system` names that interface, such as NBIA Search, PathDB, CTDC, or
  General Commons.

Those search pages are useful machine-readable access metadata, but they are not
modeled as Croissant `FileObject` payloads.

## Generate Croissant From A Snapshot

The original access-summary exporter uses Python's standard library and expects
a TCIA metadata SQLite snapshot with WordPress records. The recordset generator
also reads CSV and XLSX source metadata using the dependencies in
`requirements.txt`.

This repository does not bundle the snapshot. For local experiments, get the
latest published snapshot from the `tcia-query-skill` repository and point the
exporter at the downloaded `tcia_snapshot.sqlite` file. If you have the
`tcia-query-skill` repo checked out, the normal refresh command is:

```bash
python3 scripts/tcia_snapshot.py ensure
```

That command populates the skill's local cache with:

```text
cache/tcia_snapshot.sqlite
```

Alternatively, download the latest release assets from the TCIA query skill
repository and decompress `tcia_snapshot.sqlite.gz`.

```bash
python3 scripts/generate_tcia_croissant.py \
  --db path/to/tcia_snapshot.sqlite \
  --out croissant-output
```

Analysis Result source references (`isBasedOn` Dataset entries) are resolved
against visible Collection records in that same snapshot. Unique matches carry
the canonical Collection short title, DOI URL in `@id` and `identifier`, and TCIA
page URL. The original display label is retained as `alternateName` when it
differs. Resolution uses exact DOI/page/name evidence and unique punctuation
normalization, so `ACRIN-HNSCC-FDG-PET/CT` can resolve to
`ACRIN-HNSCC-FDG-PET-CT` without a network lookup.

Structured source relationships determine membership when supplied. Summary
text is a fallback for membership and may supplement matching sources with
explicitly inferred series counts. Ambiguous, conflicting, missing, or hidden
source identities remain labeled and are not assigned guessed DOI identifiers.
The output also identifies the matched snapshot Collection record. The
access-summary examples and SAROS pilot source references were refreshed on
December 2, 2026; see `examples/refresh-provenance.json`. The pilot inventories
retain their original generation dates.

The recordset pilot additionally requires the official `.tcia`, CSV, and XLSX
source artifacts named by the generator's `--help` output, plus the query-skill
public non-DICOM SQLite artifact. Generation records source hashes and refuses
UID mismatches or duplicate retrieval keys:

```bash
python3 scripts/generate_recordset_examples.py \
  --snapshot-db path/to/tcia_snapshot.sqlite \
  --public-non-dicom-db path/to/public_non_dicom_metadata.sqlite \
  --four-d-lung-manifest path/to/4d-lung.tcia \
  --four-d-lung-metadata path/to/4d-lung-metadata.xlsx \
  --cmb-public-manifest path/to/cmb-aml-public.tcia \
  --cmb-public-metadata path/to/cmb-aml-public-metadata.xlsx \
  --cmb-controlled-manifest path/to/cmb-aml-controlled.csv \
  --saros-info path/to/saros-segmentation-info.csv \
  --out recordset-output
```

## Validate Examples

Install the official validator:

```bash
python3 -m pip install -r requirements.txt
```

Validate one file:

```bash
mlcroissant validate --jsonld examples/4d-lung.open-manifest.croissant.jsonld
```

For the external-CSV pilot:

```bash
mlcroissant validate \
  --jsonld=examples/recordset-manifests/collections/cmb-aml/croissant.jsonld
```

Validate all examples:

```bash
python3 scripts/validate_croissant.py examples --report /tmp/croissant-validation.json
```

The report separates full JSON-LD graph/root-projection checks from unmodified
`mlcroissant` reader compatibility. The pinned reader can select a referenced
Dataset instead of the main SAROS dataset; a constructor that does not raise
is not sufficient evidence. Add `--require-stock-reader` to make those
compatibility findings fail the validation command.

Run the recordset invariants:

```bash
python3 -m unittest discover -s tests
```

## More Detail

See [docs/prototype-developer-notes.md](docs/prototype-developer-notes.md) for
the design rationale, standards strategy, mapping details, and production
questions for TCIA developers.

See
[docs/website-integration-recommendations.md](docs/website-integration-recommendations.md)
for recommendations on updating TCIA dataset page Schema.org JSON-LD, linking
Croissant files from HTML, introducing reusable ODRL policies, and connecting
stable Croissant URLs back to DataCite DOI records.
