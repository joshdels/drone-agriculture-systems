# Target architecture

> This describes the intended upload-first product. NodeODM has been retired,
> but organizations, background ingestion, web maps, and scaled storage remain
> phased target architecture until implemented.

## System shape

Keep a modular Django monolith. Django owns users, organizations, farms,
catalog metadata, permissions, workflow, and audit history. PostgreSQL/PostGIS
stores relational and vector data. Raster bytes belong in file/object storage,
not the database.

```text
Browser (server-rendered Django templates, Tailwind + Flowbite, Lucide)
        ├─ Apache ECharts dashboards (added in its phase)
        └─ MapLibre GL map workspace (added in its phase)
        │
        ▼
Django views ──▶ domain services ──▶ PostgreSQL/PostGIS
        │                │
        │                └─────────▶ file/S3-compatible storage
        │
        └── enqueue only ─▶ Celery/Redis (Phase 2)
                                  │
                                  └── calls the same services

MapLibre ──authorized request──▶ raster tile service ──▶ COG assets
```

The UI is server-rendered: Django templates styled with Tailwind + Flowbite,
no React/Vite/Node build step (Tailwind and Flowbite load from a CDN; bespoke
styling lives in `static/css/app.css`). Every page extends `app_shell.html`.
Celery tasks and Django views are adapters: they must not contain business
rules.
Services own state transitions and transactions. Pure geospatial helpers read
paths/geometries and return metadata or derived files without database access.

## Suggested Django modules

```text
apps/core/          UUID/timestamps, storage keys, geospatial helpers, audit
apps/accounts/      authentication and profile
apps/organizations/ tenant and membership roles
apps/farms/         farms, optional boundaries, management zones
apps/operations/    dated survey/import events (the "survey" record)
apps/flights/       top-level flights (cover one or more farms) and images
apps/products/      catalog, assets, versions, ingestion lifecycle
apps/maps/          layer presentation and authorized tile tokens/config
apps/observations/  annotations, assignments, field verification
apps/analysis/      runs, derived layers, method/provenance registry
apps/reports/       approved snapshots and exports (later)
```

Do not create all modules at once. Extract them as each roadmap phase begins.

## Ingestion lifecycle

Target design. Today only synchronous upload validation exists and products
stay at `uploaded`; see [processing-pipeline.md](processing-pipeline.md).

```text
uploading → uploaded → validating → ready
                         ├─ quarantined
                         └─ failed (retryable when appropriate)

ready → archived
```

1. Create a pending product and UUID-based original asset location.
2. Complete upload and record byte size/checksum.
3. Validate file structure, spatial reference, bands, bounds, and source
   compatibility.
4. Extract metadata and footprint.
5. In Phase 2, generate COG/thumbnail/statistics as separate assets.
6. Atomically publish the product as ready.

Each step is idempotent. A retry recognizes completed assets by product,
asset role, version, and checksum rather than creating duplicates.

## Tenancy and authorization

`Organization` is the isolation boundary. A user acts through an active
membership with one role. Every tenant-owned query begins from the current
membership/organization; object IDs alone never authorize access.

**Implemented transition:** `Organization` and `Membership` establish the
company hierarchy. Active organization owners and managers receive company
farm visibility, while `FarmAssignment` supports explicit manager-to-farm
assignments. Django staff remains the write-capable administrator and legacy
owner access remains for farms not yet assigned to an organization. Access is
centralized in `apps/core/access.py`.

The DRF API is mounted at `/api/`. Authenticated users receive the same scoped
read visibility as the server-rendered application; writes are restricted to
Django staff in this first API release. Tree revision history is read-only and
tree writes use the revision service so editor attribution cannot be skipped.

Non-staff users never see withdrawn, failed or quarantined products or data
derived from them. **Known open issue:** a flight spanning organizations
exposes its full coverage and track to each of them (see the
[roadmap](product-roadmap.md)).

### Portal routing

The application uses one Django authentication surface for platform staff and
company clients. After login, a central portal router sends Django staff to the
operational overview and users with an active organization membership to the
company client dashboard. Client dashboard queries continue to use
`visible_farms`; the separate presentation does not create a second security
boundary. Active membership roles may view their organization's farms and
published results, while write actions remain restricted to Django staff in
the current phase. Legacy explicitly assigned users continue to the scoped farm
catalog until their company membership is migrated.

Initial role intent:

| Capability | Owner | Manager | Analyst | Field staff | Viewer |
|---|---:|---:|---:|---:|---:|
| Manage members | yes | limited | no | no | no |
| Manage farms/surveys | yes | yes | limited | no | no |
| Upload/publish products | yes | yes | yes | no | no |
| Run/review analysis | yes | yes | yes | limited | no |
| Add field observations | yes | yes | yes | yes | no |
| View approved products | yes | yes | yes | yes | yes |

Implement permissions as named policy/service checks rather than scattered
role comparisons. Platform support access must be explicit, time-bounded, and
audited if it is ever added.

## Raster and map delivery

- Original uploads are immutable evidence.
- COG is the canonical web/analysis derivative, not a replacement original.
- Django authorizes access but should not proxy large raster bodies in
  production. Use short-lived signed URLs or an authorization-aware tile path.
- MapLibre displays farm boundaries, product footprints, raster tiles, legends,
  and vector annotations. It does not perform authoritative analysis.

## Analysis contracts

An analysis method declares accepted product categories/bands, parameters,
units, output types, and a version. A run stores source asset checksums and
creates new output products/layers. Publication can require analyst review.
Failures never modify the source product.

Human tags such as dry or wet are observations unless produced by a named,
versioned method. Keep machine candidates and reviewed findings distinct.

## Operational baseline

- Structured logs with organization/product/job correlation IDs.
- Job duration, queue depth, failures, retries, storage, and tile latency
  metrics before production scale.
- PostgreSQL backups plus object versioning/backup; test restoration.
- Retention and deletion workflows that cover originals, derivatives, cache,
  audit records, and backups.
- UTC storage, Asia/Manila display, hectare presentation, and low-bandwidth
  pages by default.
