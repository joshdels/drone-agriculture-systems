# Product strategy and roadmap

## Product position

The product is a shared imagery record for Philippine farm operators. It helps
a farm manager receive a georeferenced orthomosaic from any drone service,
organize it by farm and survey date, inspect it on a map, assign follow-up to
staff, and retain analysis results and field observations in one catalog.

It is not initially a photogrammetry engine or an autonomous agronomist. The
commercial promise is reliable farm imagery organization and traceable
decision support.

## Users and jobs

| User | Primary job |
|---|---|
| Organization owner | Manage account access, farms, retention, and exports |
| Farm manager | Review current conditions, compare surveys, and assign checks |
| Analyst/agronomist | Validate layers, create interpretations, and issue reports |
| Field staff | View assigned farms, locate findings, add photos/notes/status |
| Viewer/client | Read approved maps and reports without editing source data |
| Platform operator | Support imports and jobs without routine farm access |

Start with organization-wide roles. Add per-farm assignments only after real
customers demonstrate the need; a second permission hierarchy too early will
make every query and test harder.

## Core business flow

```text
Create organization and invite staff
  → register farm (boundary can follow later)
  → create dated survey/import
  → upload orthomosaic or provider-generated layer
  → validate and publish to product catalog
  → view/compare on map
  → run compatible analysis or add reviewed annotations
  → assign field verification
  → publish/export report
```

Every derived result links to its source product and method. Corrections create
a new version rather than rewriting history.

## Product catalog

The catalog is provider-neutral. A product has a category, acquisition date,
sensor/source, lifecycle status, spatial footprint, resolution, assets,
provenance, and visibility. Categories can grow without adding a model for
each one.

| Family | Examples | Entry rule |
|---|---|---|
| Base imagery | RGB, multispectral, thermal orthomosaic | Upload from a trusted producer |
| Vegetation | NDVI, NDRE, canopy/vigor zones | Required bands and method recorded |
| Water/stress | dry/wet zones, thermal anomaly, drainage concern | Mark method and require field validation |
| Terrain | DSM, DTM, elevation, slope, contours | Suitable elevation source and CRS required |
| Management | scouting zones, annotations, treatment zones | Human approval and source links required |
| Deliverables | map image, CSV/GeoJSON export, PDF report | Versioned snapshot of approved data |

Do not market RGB visual classification as NDVI, and do not use Ceres AI names
or imply equivalent proprietary models. Borrow the useful catalog concept:
multiple dated, explainable layers supporting a farm decision.

## Phased roadmap

### Phase 0 — simplify the prototype (completed)

- NodeODM-specific development is frozen and its runtime integration retired.
- Processing models, worker commands, settings, dependency, Docker services,
  URLs, templates, and tests were removed in a controlled migration series.
- Preserve reusable farm, storage, raster metadata, and access-control code.
- Decide how disposable prototype data will be migrated before removing tables.

Exit gate: the app boots and tests pass with no external processing service or
PyODM dependency, and the schema migration path is documented.

### Phase 1 — catalog foundation

- Organization and membership roles.
- Farm profile with Philippine address fields and optional boundary.
- Survey/import event with optional flight metadata.
- Direct GeoTIFF upload, protected download, metadata, checksum, preview,
  lifecycle status, search and filtering.
- Audit events for membership and product publication changes.
- Server-rendered Django templates with Tailwind and Flowbite (the React
  prototype is retired); migrate remaining Bootstrap workflows incrementally.

Exit gate: a manager and analyst can collaborate without seeing another
organization's farm, and a valid orthomosaic can be found later by farm/date.

#### Release A status

**Implemented:** organizations and memberships, farms, surveys, optional
flights, validated GeoTIFF upload with SHA-256 and footprint, immutable
original assets, processing and review status fields, audited withdrawal,
protected download, and the QC data model with assignment grant/revoke. See
[processing-pipeline.md](processing-pipeline.md).

**Not yet implemented:** previews at upload, catalog search and filtering,
general audit events, and the QC review service and publication gate
(Release B). Because nothing is gated on review yet, clients can see
unreviewed products.

#### Known limitations

- A withdrawn product still offers "Run analysis" to staff. Submitting the
  withdraw form again for it reports success but discards the new reason.
- The product page shows only type, CRS, size and any preview or analyses. It
  omits capture date, uploader, checksum, resolution and band count. Capture
  date is not stored on the product.
- Analysis result pages print raw dictionaries and unrounded numbers for some
  results. Elevation units are assumed to be metres.
- There is no navigation drawer below 1024 px; the menu button does nothing.
- The product UI uses the public Forest/Lime palette, not the slate and
  emerald palette in `templates/AGENTS.md` and `DESIGN.md`.

#### Open security item

A flight that covers farms from more than one organization exposes its whole
coverage footprint and GPS track to users who can see any one of those farms.
This predates Release A, lives in `apps/flights` visibility, and is tracked as
a separate follow-up. Do not link one flight across organizations until it is
fixed.

### Phase 2 — reliable ingestion and map

- Add Celery/Redis for validation and derivative generation.
- Convert a working copy to COG; create thumbnail/footprint/statistics.
- Authorized map tile delivery, layer legend/opacity, farm boundary overlay.
- Clear failed/quarantined upload states and safe retry.
- Begin S3-compatible storage before production data volume grows.

Exit gate: large-file work never ties up a web request, retries are idempotent,
and a published raster renders within acceptable time on representative rural
connections.

### Phase 3 — field interpretation

- Point/polygon annotations with controlled tags: dry, wet, pest concern,
  nutrient concern, lodging, damage, and other.
- Assignment, priority, due date, field photo/note, status, and reviewer.
- Side-by-side or swipe comparison of two survey dates.
- Mobile-friendly, low-bandwidth views; offline sync only after usage proves it.

Exit gate: a map finding can be assigned, verified in the field, reviewed, and
traced back to its source layer.

### Phase 4 — measured analysis

- Zonal statistics by farm/management zone.
- NDVI/NDRE only for compatible multispectral inputs.
- Terrain derivatives from suitable DSM/DTM inputs.
- Threshold-based candidate zones with explicit parameters and analyst review.
- Versioned PDF/CSV/GeoJSON reports with limitations and provenance.

Exit gate: benchmark fixtures make results reproducible, and each output states
method, inputs, units, limitations, and review status. Outputs are decision
support, not guaranteed diagnoses.

### Later, after demand

Resumable multipart uploads, organization quotas/billing, public API, external
provider imports, custom agronomy models, offline field synchronization, and
portfolio analytics. Raw-image photogrammetry should be a separate service or
partner integration if the business later proves it is needed.

## Architecture growth gates

- Add Celery when work regularly exceeds a normal HTTP request or needs retry.
- Add object storage before multi-GB production datasets, not after disks fill.
- Add a tile service when map display begins; do not stream source GeoTIFFs
  through Django.
- Add farm-level permissions only when organization roles are insufficient.
- Add a generic API only for a named client/integration, not speculatively.
- Split services only when independent scaling or failure isolation is proven.

## Success measures

- Time from upload completion to a usable catalog/map product.
- Percentage of uploads published without operator intervention.
- Failed-job retry success and duplicate-product rate (target: zero).
- Weekly active farms and repeat survey uploads.
- Findings assigned, field-verified, and closed.
- Cross-organization access incidents (target: zero).
- Storage and processing cost per survey/hectare.
- Report turnaround time and customer renewal/retention.

## Philippine launch considerations

- Pilot with a narrow crop/region and real agronomist review before generalizing.
- Support hectares, Philippine administrative locations, Asia/Manila display,
  intermittent connectivity, and common local phone workflows.
- Define who owns uploaded imagery and derived layers in customer contracts.
- Establish consent, retention, breach response, and data-subject processes
  before production; obtain legal advice on Data Privacy Act obligations.
- Validate drone-service and survey operations against applicable CAAP rules;
  this platform stores products but does not itself authorize flight.
- Treat agronomic findings as decision support and require ground truth before
  costly treatment decisions.
