# Example Croissant Files

Use the [generated TCIA catalog](../catalog/README.md) for current Croissant
access summaries. For the access-summary model used by the WordPress pilot,
see the [4D-Lung catalog JSON-LD](../catalog/collections/4d-lung/croissant.jsonld),
which describes the download and points to its `.tcia` manifest.

The top-level files below are snapshots of the access-summary model for local
validation.

| File | Demonstrates |
| --- | --- |
| `4d-lung.open-manifest.croissant.jsonld` | Public DICOM dataset with a TCIA Data Retriever manifest and IDC as the downstream storage/access route. |
| `cmb-aml.radiology-pathology-external-clinical.croissant.jsonld` | Controlled-access CTDC radiology manifest, open radiology manifest, Aspera pathology package, PathDB pathology search URL, and external clinical-resource signal. |
| `breast-cancer-screening-dbt.noncommercial.croissant.jsonld` | Open dataset with noncommercial licensing, useful for testing CC BY-NC policy handling. |
| `hnscc.mixed-access.croissant.jsonld` | Mixed open/controlled dataset with controlled DICOM manifests routed through General Commons plus direct open clinical files. |
| `saros.analysis-result-nifti-derived.croissant.jsonld` | Analysis Result example with open NIfTI/ZIP segmentation outputs and source-image context derived from controlled, CC BY, and CC BY-NC source image manifests. |

Important: `mlcroissant.Dataset(...).records("download-...")` returns metadata
about a TCIA download/access row. For manifest rows, it does not return the
payload files behind the manifest.

The examples also include Schema.org-aligned fields that support website
integration, including `alternateName`, `includedInDataCatalog`, and
`conditionsOfAccess`. These are intended to mirror the page-level Schema.org
recommendations while keeping Croissant as the richer linked metadata document.

SAROS is intentionally different from the Collection examples. Its current
Analysis Result downloads are the derived segmentation artifacts, while its
`isBasedOn` metadata points back to source collections and source-image access
rows so downstream tools can see the derivation context without treating source
images as SAROS result payloads.

This is a selected sample set; absence here does not establish whether another
TCIA dataset is available.

## December 2, 2026 refresh

The five access-summary examples above were regenerated using the December 2
published metadata bundle (`ed076126214e007ade3135878b7f31eb81eadcc55ca1b3477b78345efbe7b88d`).
Both SAROS documents now include canonical Collection names, DOI identifiers,
and TCIA page URLs for all 28 source Collections. The external-CSV pilot's
inventories, routes, and original dataset metadata were retained; only its
Dataset source references and associated file hashes were refreshed. See
[`refresh-provenance.json`](refresh-provenance.json) and the pilot's generation
summary for the distinct source dates and checksums.

To repeat a refresh from a checksum-verified published snapshot and its bundle
manifest:

```bash
python3 scripts/refresh_examples.py --db /path/to/tcia_snapshot.sqlite \
  --bundle-manifest /path/to/tcia_metadata_v2_bundle_manifest.json
```

These are full access summaries, not bounded transfer samples. A manifest may
expand to a complete cohort or a large archive. For TDR citation testing, review
the Croissant component list first and use metadata-only CLI mode (`--meta`) if
you do not want payload transfers.

The pinned `mlcroissant==1.1.0` reader can select a referenced `isBasedOn`
Dataset as the root instead of the SAROS document itself. Check the returned
metadata name and recordset count, not just whether construction raises an
exception. The JSON-LD graph and a validation projection of the root without
`isBasedOn` are checked separately; this limitation is not a claimed whole-file
reader pass. TDR reads the main JSON object directly and is not affected by
this particular root-selection issue.


Reproduce the scoped validation and record stock-reader compatibility:

```bash
python3 scripts/validate_croissant.py examples --report /tmp/croissant-validation.json
```

Use `--require-stock-reader` when whole-file interoperability with the pinned
reader is a publication gate. Without that flag, the JSON report still records
every stock-reader failure or wrong-root result separately.


The catalog-publication update also preserves the URL filename and extension in
`FileObject.name`. Human download labels remain in RecordSet names, descriptions
and `TCIA download title`. For instance, a `Patient Mapping` access row can save
as `Pseudo-PHI-DICOM-Dataset-patid_crosswalk-1-1-1.csv` without changing the
WordPress title. These refreshed examples use the same mapping as the catalog.

## Future direction

The [CSV-backed 4D-Lung prototype](recordset-manifests/collections/4d-lung/croissant.jsonld)
shows how Croissant fields can map to CSV columns for individual DICOM series.
We plan to revisit this design once richer manifests have replaced the legacy
`.tcia` files and are deployed consistently across all TCIA data types. The
[`recordset-manifests/` directory](recordset-manifests/) contains the prototypes,
their CSV files, and validation notes.
