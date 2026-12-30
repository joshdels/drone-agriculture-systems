# Philippine Farm Imagery Catalog

An upload-first Django platform for Philippine farm teams to catalog
georeferenced orthomosaics, view them by farm and survey date, record map
observations, and retain traceable analysis products.

Target workflow:

**Organization → Farm → Survey → Uploaded Product → Map → Analysis → Report**

Farm boundaries are optional. A **flight** is a top-level capture event that
can cover one or more farms (a single drone flight often spans several), so it
is linked to farms by a many-to-many and carries its own optional coverage
footprint. The orthomosaic or another provider-generated geospatial product is
the input; raw-image photogrammetry is outside the current product scope.

## Current status

The NodeODM integration and processing worker have been retired. Existing
product records migrate from processing jobs to their operation/survey record.

Access is interim: active organization members get read access to their
organization's farms, and only staff can write.

- An **admin** is a Django staff user (`is_staff=True`): sees every farm,
  operation and flight, and is the only role that can create, edit or delete
  them.
- A **manager** is a regular user assigned to farms (`Farm.managers`). They see
  only their assigned farms and the flights that cover them (farm by farm — a
  flight touching an unassigned farm does not list that farm, though its full
  footprint and track are still visible), read-only.

Visibility is centralized in `apps/core/access.py`. Organization membership
and validated GeoTIFF upload are implemented; QC review and publication gating,
queued processing and map layers are not. Analysis outputs are decision
support, not guaranteed diagnoses. See the
[roadmap](docs/product-roadmap.md) for known limitations.

Domain model as built today:

```text
User (is_staff = admin)
  │ owns / assigned via Farm.managers (read-only)
  ▼
Farm ── optional Boundary
  └─ Operation (survey) ── Product ── AnalysisRun
                             └─ ProductAsset

Flight ══ covers one or more ══ Farm        (many-to-many)
   └─ FlightImage
```

## Technology direction

The backend foundation remains Python 3.12, Django 5.1, GeoDjango,
PostgreSQL/PostGIS, Rasterio/GDAL, Docker Compose, and `uv`. The UI is
server-rendered Django templates styled with Tailwind CSS and Flowbite
components, with Lucide icons. There is no separate frontend build step or
Node toolchain: Tailwind and Flowbite load from a CDN and the bespoke
component styling lives in `static/css/app.css`.

Celery/Redis, S3-compatible storage, Cloud-Optimized GeoTIFF generation,
MapLibre, and raster tile delivery are phase-gated additions, not dependencies
to add before their workflows are implemented.

## Screenshots

The public landing page and the product UI are two separate surfaces (see
`DESIGN.md`): an editorial Forest/Lime marketing site, and a dense, map-first
emerald dashboard.

![Verdant landing page — aerial plantation hero](static/img/hero-plantation.jpg)

| Overview | Farms |
|----------|-------|
| ![Overview dashboard: coverage, capture activity, and weather](static/img/shot-overview.jpg) | ![Farms list and portfolio map across the Philippines](static/img/shot-farms.jpg) |

| Flights | Client portal |
|---------|---------------|
| ![Flights map showing drone capture paths over a farm](static/img/shot-flights.jpg) | ![Client portal: a grower's farms, surveys, and results](static/img/shot-portal.jpg) |

Screenshots are real app views; imagery provenance is logged in
`static/img/CREDITS.md`.

## Planned first release

- Organizations and staff roles: owner, manager, analyst, field staff, viewer
  (interim today: admin = Django staff, plus farm-assigned read-only managers).
- Farms with Philippine location fields and optional boundaries.
- Dated survey/import records, and top-level flights that can span farms.
- Validated GeoTIFF upload and a protected, searchable product catalog.
- Immutable originals, checksums, spatial metadata, provenance, and audit.
- A path to maps, annotations, field verification, and compatible analyses.

## Development

Current prototype commands remain:

```bash
uv sync
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver
uv run pytest
```

Read [AGENTS.md](AGENTS.md) before changing code. Never claim tests pass unless
they were run.

### Development login

For local development only, `make run` and the development Compose stack create
this account when it does not exist:

Run `make dev-user` to create the account or reset its password. The username
and password come from `DEV_USER_USERNAME` and `DEV_USER_PASSWORD` in the
ignored `.env`; change them for any shared environment. The command refuses to
run when `DEBUG=false`.

`make seed-demo` adds demo farms. Set `SEED_ADMIN_PASSWORD` and
`SEED_MANAGER_PASSWORD` first; without them the new demo accounts have no
usable password.

## Planning documents

- [Product strategy and phased roadmap](docs/product-roadmap.md)
- [Target architecture](docs/architecture.md)
- [Frontend architecture and responsive rules](docs/frontend.md)
- [Target data model](docs/database.md)
- [Scaling and production architecture](docs/scaling-plan.md)
- [Future expansion](docs/future-expansion.md)
- [Product ingestion pipeline](docs/processing-pipeline.md)
- [Installation](docs/installation.md)
- [SEO, social, and answer-engine metadata](docs/seo.md)
- [Agent tooling and efficient routing](docs/agent-tooling.md)
