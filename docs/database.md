# Target data model

> Planning schema, not the current migrated schema.

```text
User ──< Membership >── Organization ──< Farm ──< Survey
                                                  └──< Product ──< ProductAsset
                                                        ├──< AnalysisRun ──< AnalysisLayer
                                                        └──< Observation ──< FieldUpdate

Flight >──────── covers (many-to-many) ────────< Farm
   └──< FlightImage
```

A flight is **top-level**: a single drone flight can cover several farms, so it
is linked to farms by a many-to-many (not nested under one survey/farm) and
carries its own optional coverage footprint.

**Implemented transition:** `Organization` and `Membership` provide the
company hierarchy and record role, invitation source, membership status and
join time. `Farm.organization` remains nullable so existing installations can
migrate without inventing a company. Legacy `Farm.owner` remains during the
transition. `FarmAssignment` is the auditable manager-to-farm relationship.

## Core records

| Record | Purpose and notable data |
|---|---|
| Organization | Customer/tenant, name, status, settings |
| Membership | User, organization, role, status, invited/accepted timestamps |
| Farm | Organization, name/code, crop notes, barangay/city/province, optional boundary and area; interim `owner` + read-only `managers` M2M |
| Survey | Farm, capture/import date, source/provider, season/crop context, status (the `Operation` model today) |
| Flight | Top-level capture event covering one or more farms (M2M to Farm): owner, drone, sensor, altitude, flight date, optional coverage footprint/area; no raw imagery required |
| FlightImage | Flight, original filename, stored image (immutable), size, EXIF/GPS metadata |
| Product | Survey, category, title, lifecycle/review status, footprint, capture time, source and lineage |
| ProductAsset | Product, role, storage key, media type, size, checksum, CRS, bands, resolution, metadata, version |
| AnalysisRun | Organization, method/version, inputs, parameters, status, reviewer, timings, error |
| Tree | Farm, WGS84 point, active/inactive state, source product, current version |
| TreeRevision | Immutable tree snapshot, version, editor, timestamp, reason and source product |
| AnalysisLayer | Run, output product/asset, legend, units, statistics |
| Observation | Farm/survey/product, geometry, tag, severity/confidence, author, review status, assignment |
| FieldUpdate | Observation, status, note/photo, author and timestamp |
| AuditEvent | Actor, organization, action, target reference, timestamp, safe metadata |

## Implemented: provenance and QC foundation

The records below exist in the schema. Only upload, original-asset
registration, withdrawal and QC assignment grant/revoke have services.
Validation runs, clipping, product generation, QC review recording, review
queues and the publication gate are **planned**; their tables are not written
to yet. QC assignments have a service but no web, API or admin screen.

| Record | Notes |
|---|---|
| Product | `uploaded_by`, `processing_status`, `review_status`, `review_round`, EPSG:4326 `footprint`, `current_asset`, `approved_asset` |
| ProductAsset | Unique `(product, role, variant, version)`; checksum, size, method, parameters, source asset |
| ValidationRun / CheckResult | One validator attempt and its check outcomes |
| BandDeclaration | Band role, declared by sensor metadata or an operator |
| ProcessingRequest / RequestedProduct | Requested output types and their state |
| QCAssignment | Staff user, stage (QC1/QC2), organization; revoked, not deleted |
| QCReview | Append-only decision; stores the reviewed asset and a checksum (the match between them is not yet enforced) |
| GISSettings | Singleton clip margin, default 10 m, 0 to 100 m |

Database rules: same-product composite foreign keys (deferred), one QC review
per product, stage and round, one stage per reviewer in a round, and a trigger
that rejects `UPDATE` and `DELETE` on QC reviews (the model and queryset
reject them too). Check constraints limit every status, role and severity
enum to its listed values. `review_status = approved` requires an
`approved_asset`, a product has at most one `original` asset, and an original
needs a non-blank `sha256`. Assets use UUID storage keys.

Staff can withdraw a product (who, when and why are recorded). Non-staff then
cannot see it or its analyses. Files are kept, so withdrawal is **not**
erasure; a retention and erasure workflow is planned. A farm with products
cannot change or leave its organization, and a survey with products cannot
move farms.

Surveys and products protect their history: a farm or survey with products
cannot be deleted, and products have no API or admin delete. Run
`python manage.py backfill_assets` once to hash originals uploaded before
assets existed. The production start script runs it on each deploy.

## Important constraints

These are target rules; the section above lists what is enforced today.
`AuditEvent`, `AnalysisLayer`, `Observation` and `FieldUpdate` in the core
records table are planned.

- One membership per `(organization, user)`; disabled memberships grant no
  access.
- Tenant-owned relations must resolve to the same organization.
- Product assets are unique by `(product, role, version)` and store a checksum.
- A derived product records its source product/assets and method version.
- Published products need a valid primary asset and required metadata.
- Geometries use SRID 4326 for catalog/search; raster native CRS remains in
  asset metadata. Area calculations use an appropriate projected/equal-area
  CRS and are stored in square metres.
- Enumerations use stable machine codes; labels may later be localized.

## Lifecycle rather than deletion

Use active/archived states for farms and products. Quarantine invalid uploads.
Analysis records and audit history are append-oriented. A separate, authorized
retention workflow performs permanent file and record deletion and records the
outcome.

Tree totals are calculated from current `Tree` records rather than stored as
authoritative counters on `Farm`. Tree service/API writes append an immutable
`TreeRevision` identifying the editor.

Products remain farm-survey scoped: `Product -> Operation -> Farm`.
`Operation.flight` optionally records the capture flight, allowing one flight
to produce distinct surveys and products for several farms. `ProductKind` is
an administrator-extensible classification with raster, vector, point, table,
report and other data forms.

For local review, `python manage.py seed_demo_data` idempotently creates three
Philippine demo farms, twelve products (including nine synthetic WGS84
GeoTIFFs: three-band RGB, DSM and DTM), 33
versioned tree points, three flights, and 36 ordered GPS track points. Farm and
flight maps serve these points and reconstructed paths as authorized vector
tiles; source GeoTIFFs are not downloaded directly into MapLibre.

## Migration from the prototype

Do not rewrite applied migrations. Add organization/membership and new catalog
structures, backfill or deliberately discard prototype data, switch reads and
writes, then remove legacy processing tables in later migrations. Document the
chosen policy before destructive schema changes.
