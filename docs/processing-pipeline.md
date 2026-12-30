# Product ingestion pipeline

The platform ingests already-created geospatial products. It does not turn raw
drone photographs into orthomosaics.

## Implemented now (Phase 1)

Web, API, admin and seed raster uploads share
`apps.products.services.ingest_upload`. It runs synchronously in the request.
(The seed's tree-count placeholder is created directly.)

1. Only active Django staff can upload.
2. Request bodies are capped from `Content-Length` before they are read.
3. The file must be non-empty, within `MAX_PRODUCT_UPLOAD_SIZE_MB` (interim
   500) and carry a TIFF signature. Only the GDAL GTiff driver is used.
4. It must have a CRS and stay within the pixel, band and block-size limits.
   Identity, degenerate, non-finite or off-Earth transforms are rejected.
5. NDVI product types or kinds are rejected. A DSM or DTM needs exactly one
   data (non-alpha) band.
6. Every pixel is read to catch truncated files.
7. The media volume must have free space; the file is hashed (SHA-256) and
   stored unmodified under a UUID `.tif` key.
8. The product records its uploader, size, CRS, spatial metadata and an
   EPSG:4326 `footprint`, plus an `original` `ProductAsset`.

The footprint is the raster's bounding box, not the outline of its valid
pixels. Only the bounds are transformed; the source is never reprojected.

The web upload form offers orthomosaic, DSM, DTM, RGB and other. No sensor or
band content is verified: a file is accepted on its structure and
georeferencing, not on what it measures. Ingestion does not check farm
overlap, quarantine files, record band declarations, or generate previews,
thumbnails or COGs.

**Integrity.** The SHA-256 is recorded at ingest, or by
`python manage.py backfill_assets` for older originals; backfilled assets have
`method="backfill"`. Nothing re-verifies stored files against it yet.
Backfill does not populate footprints for older products. The production start
script runs it on each deploy and reports failures without stopping the boot.

**Withdrawal.** Staff can withdraw a product from its web page. A reason is
required, and `withdrawn_by` and `withdrawn_at` are recorded. Files are kept.
There is no un-withdraw action.

**Visibility.** Non-staff users do not see withdrawn, `failed` or
`quarantined` products, their analyses, or the trees, tree revisions, counts
and map tiles sourced from them. Review status does not hide anything yet:
clients can see unreviewed products. The product page labels them
"Unreviewed".

`processing_status` allows `uploaded`, `validating`, `georef_ok`, `clipped`,
`deriving`, `processed`, `quarantined` and `failed`. Upload leaves a product
at `uploaded`; no code path sets any other value yet.

A hard-killed worker can leave a file behind.
`python manage.py sweep_orphaned_originals` lists files older than 24 hours
that no record references; add `--delete` to remove them.

## Planned (not implemented)

| Capability | Phase |
|---|---|
| QC review/approval service and publication gate: who may record QC1/QC2, checksum must match the asset, QC1 before QC2, reviewer is not the uploader | Release B |
| Queued validation, quarantine/failed states, farm-overlap check, retry | Phase 2 |
| Resumable upload for real orthomosaics (roughly 500 MB to 2 GB) | Phase 2/5 |
| COG, thumbnail and tile generation; product map | Phase 2/3 |
| NDVI and other vegetation/stress indices, only for sensor bands that support them | Phase 4 |
| Erasure/purge and retention policy under the Data Privacy Act (needs legal input) | Not scheduled |

Analysis outputs are decision support, not guaranteed diagnoses. Verify
findings in the field.

## Target lifecycle

The sections below describe the target design, not current behaviour. The
state names implemented today are the `processing_status` values above.

```text
uploading → uploaded → validating → deriving → ready
                         ├───────────────→ quarantined
                         └───────────────→ failed

ready → archived
```

The first catalog release can validate synchronously for small development
fixtures, but the state model must be retained. Phase 2 moves validation and
derivative generation to Celery without moving business logic into tasks.

## Stages

1. Authorize the organization member and create a pending product.
2. Allocate a UUID storage key and receive the original without trusting its
   filename or client MIME type.
3. Record size and SHA-256 checksum; reject configured size/type violations.
4. Open the file with Rasterio and validate CRS, transform, dimensions, bands,
   nodata, bounds, and plausible overlap with the farm when a boundary exists.
5. Persist normalized metadata and EPSG:4326 footprint.
6. Generate a COG, thumbnail, statistics, and legend as separate assets when
   the product type requires them.
7. Atomically mark the product ready; only ready assets appear in normal maps.

## Retry and duplicate rules

- An ingestion attempt has a stable ID and explicit status.
- Stages check durable output before doing work again.
- Product assets are unique by product, role, and version.
- Checksums detect an identical upload but do not automatically merge records
  across organizations.
- Temporary output is written to a unique work path and promoted only after
  validation completes.
- Retrying a failed job never mutates the immutable original.
- A dead-letter/failed state retains a safe error summary and correlation ID.

## Failure handling

Quarantine malformed, unreferenced, implausibly located, or unsupported files.
Do not expose quarantined files through maps or ordinary download links.
Operators can inspect technical metadata without receiving routine access to
the customer's imagery. Users get actionable, non-sensitive error messages.

## Security boundaries

Upload, download, tile, preview, job status, and derived assets require the
same organization authorization. Validate decompressed size and paths for any
future archive input. Raster parsing occurs in a constrained worker with CPU,
memory, disk, and time limits once background processing is introduced.
