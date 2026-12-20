# apps/AGENTS.md — Backend rules

Rules for the Django apps. Read the root `AGENTS.md` first (product purpose,
technology direction, phases, token discipline). This file governs everything
under `apps/`.

## 1. Target domain model

Target shape (Organization/Membership and tree inventory are now implemented
as a backwards-compatible transition):

```text
User ── Membership ── Organization
                         └─ Farm ── optional Boundary
                              └─ Survey ── Product
                                            ├─ ProductAsset
                                            ├─ AnalysisRun ── AnalysisLayer
                                            └─ Observation / Annotation

   Flight ══ covers one or more ══ Farm         (many-to-many)
      └─ FlightImage
```

- `Organization` is the customer/account boundary.
- Membership roles start with owner, manager, analyst, field staff, and
  viewer. Permissions are organization-scoped; farm assignment can be added
  only when customers need it.
- `Survey` (modelled as `Operation`) is one dated capture/import event and is
  the comparison unit; `Product` and its analyses hang off a survey.
- A `Flight` is a **top-level** capture event, not nested under one farm: a
  single flight can cover several farms, so `Flight` relates to `Farm` by a
  many-to-many and carries its own optional `coverage` footprint. A survey may
  reference a flight; a flight is optional.
- `Product` is a catalog record such as RGB orthomosaic, NDVI, drought/stress,
  DSM, DTM, slope, drainage/wetness, prescription zone, or report.
- `ProductAsset` separates the logical product from original, COG, thumbnail,
  legend, and export files.
- `AnalysisRun` records parameters, software/method version, status, and
  provenance. Never overwrite prior results.
- `Observation`/`Annotation` stores human interpretation such as dry, wet,
  pest concern, lodging, damage, and inspection notes.

All access is granted through active organization membership. Never rely only
on a user FK once organization tenancy is introduced.

### Implemented transition

Legacy farms without an organization continue to use the simpler model:

```text
User (is_staff = admin)
  │
  ├─ owns ─────────────► Farm ── optional Boundary
  │                        └─ Operation (survey) ── Product ── AnalysisRun
  ├─ assigned via ────────┘  (Farm.managers M2M, read-only)
  │
  └─ owns ─────────────► Flight ══ covers one or more ══ Farm
                            └─ FlightImage
```

- An **admin** is a Django staff user (`is_staff=True`): sees every farm and
  everything beneath it, and is the only role that may create, edit or delete
  farms, operations and flights.
- Active organization members see their company's farms and published results
  read-only in the client portal. Regular users may also be assigned through
  the auditable `FarmAssignment` relation and see only assigned farms (plus the
  flights covering those farms), read-only. Django staff remains the only
  write-capable role in the current phase.
- Visibility lives in `apps/core/access.py` (`is_admin`, `admin_required`,
  `visible_farms`, `visible_flights`); views stay thin and deny by default.
- `Farm.organization` remains nullable only for migration compatibility. New
  company-owned farms should set it; authorization remains deny-by-default.

## 2. Coding conventions

- Business logic lives in service modules (`apps/<app>/services.py`), never in
  views, models, tasks, or templates. Views and Celery tasks only orchestrate
  services.
- Shared building blocks live in `apps/core`; per-domain logic lives in its
  app. Keep geospatial primitives pure: paths/geometries in, data out, no DB.
- Model job state explicitly and make ingest/analysis steps idempotent so a
  retry cannot create duplicate products or corrupt files.
- Keep functions small; prefer explicit over clever; line length about 79.
- Inspect existing code before creating components. Historical processing
  migrations remain only to migrate existing databases; do not rebuild that
  workflow.

## 3. Upload and geospatial rules

- Accept GeoTIFF first. Validate MIME/signature, size, CRS, transform, bounds,
  band count, nodata, and farm-area plausibility before publication.
- Quarantine uploads until validation succeeds. An invalid file must remain
  diagnosable without appearing in the usable catalog.
- Preserve the original file. Derived COGs, thumbnails, tiles, statistics, and
  exports are separate versioned assets.
- All storage keys are UUID-based; never use a user filename as a path.
- Normalize metadata to EPSG:4326, but do not reproject the immutable source.
- Record provenance: uploader, capture date, source/provider, sensor, CRS,
  resolution, checksum, processing method/version, and parameters.
- Web georeferencing is a later, explicit workflow for images without spatial
  reference. Preserve control points, residual/error metrics, operator, and
  output as a new asset; never silently replace the input.
- Never present NDVI from RGB-only imagery. Index compatibility depends on
  actual sensor bands and must be validated.

## 4. Database and migration rules

- Every model change requires a migration committed in the same change.
- Never edit an applied migration; add a new one.
- Reuse UUID primary keys and timestamps from `apps.core.models`.
- Use database constraints for tenant consistency and uniqueness where
  practical. Services must also validate cross-object relationships.
- Prefer soft archival/status changes for business records and products;
  destructive deletion needs a defined retention policy and audit trail.

## 5. Security and Philippine operating context

- Use Django auth and organization-scoped authorization on every view,
  download, map asset, task, and query.
- Use deny-by-default role checks and test cross-organization isolation.
- Downloads and tile access must be authorized; do not expose production
  media as guessable public URLs.
- Keep credentials in environment variables; never commit secrets or farm
  imagery.
- Collect only necessary personal data. Plan retention, export, correction,
  and deletion processes consistent with the Philippine Data Privacy Act and
  confirm requirements with qualified counsel before production.
- Store timestamps in UTC and display in Asia/Manila by default. Store area in
  square metres and display hectares; support barangay/municipality/province
  fields and intermittent rural connectivity.
- Analysis outputs are decision support, not guaranteed agronomic diagnoses.
  Show method, confidence/limitations, and require field verification.
- When a view or service reaches an external service (e.g. a weather lookup),
  send only non-identifying values, cache the result to respect rural
  bandwidth, and fail to a visible error state — never leak farm, user, or
  account detail off-box.
