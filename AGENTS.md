# AGENTS.md — Development instructions

Persistent instructions for any agent or developer working in this repo.
**Read this before making changes.**

## 0. Token discipline — use RTK first

This repo uses **RTK (Rust Token Killer)** to compress command output before it
reaches the model. Keep it wired and use it *first*, before other work:

- One-time per machine, then restart the agent:
  ```bash
  rtk init -g --agent claude   # Claude Code
  rtk init -g --agent codex    # Codex
  ```
  This installs a Bash hook that transparently rewrites commands (e.g.
  `git status` → `rtk git status`) so their output reaches the model compressed.
- Verify with `rtk gain` — it must show the savings dashboard, not
  "command not found". If it is missing you installed the wrong `rtk` crate
  (name collision with Rust Type Kit); reinstall from the official source
  (`brew install rtk`, winget `rtk-ai.rtk`, or the install script at
  <https://www.rtk-ai.app/docs/getting-started/installation/>).
- The hook only compresses **Bash** output; it does not touch the built-in
  Read / Grep / Glob tools. Prefer Bash for bulky output (logs, diffs, test
  runs) so RTK can shrink it, and keep file reads targeted.
- `rtk bypass <command>` runs one command unfiltered when you genuinely need
  raw output for troubleshooting.

The `rtk-tokens` skill (`.claude/skills/rtk-tokens/`) holds the full workflow
and is usable by both Claude and Codex.

## 1. Nested instructions

This file is deliberately short. Area-specific rules live in nested
`AGENTS.md` files; read the nearest one for the directory you are working in
(both Claude Code and Codex merge AGENTS.md from the repo root down to the
working directory):

- `apps/AGENTS.md` — target domain model, interim access/tenancy, coding
  conventions, upload & geospatial rules, database & migrations, security and
  the Philippine operating context.
- `templates/AGENTS.md` — frontend, layout, map/chart, and accessibility rules.
- `tests/AGENTS.md` — testing requirements.
- `docs/AGENTS.md` — documentation requirements.
- `.claude/agents/README.md` — the development subagent roster (planner,
  developer, tester, cybersec, db-manager, gis-scientist, e2e-feedback,
  docs-writer) and the lead-orchestrated routing between them. Developer
  workflow only, not an application dependency; see `docs/agent-tooling.md`.

Keep this split intact: when a rule is area-specific, add it to the nested file,
not here. The root stays a short map plus the cross-cutting product, technology,
and phase direction below.

`DESIGN.md` (repo root) holds the **public-facing** visual identity — brand
palette (Forest/Lime/Cream/Ink), typography, imagery rules, and component
standards for marketing and authentication pages. Read it before building or
restyling any public page. It complements `templates/AGENTS.md`, which governs
the product UI; the two surfaces keep separate palettes on purpose.

## 2. Product purpose and boundaries

Build a Philippine agricultural imagery catalog for farm managers and their
staff. The system receives already-created, georeferenced orthomosaics and
related products, places them on a farm map, and records observations and
analysis results over time.

Primary workflow:

**Organization → Farm → Survey → Uploaded Product → Map → Analysis → Report**

- A survey may reference a drone flight, but a flight is optional.
- A farm boundary is useful but optional during onboarding.
- An orthomosaic or other georeferenced product is the primary input.
- Keep original uploads immutable and preserve provenance.
- Do not build photogrammetry or integrate NodeODM in the current product.
- Keep analysis provider-neutral. Ceres Imaging is a product-category
  reference, not an integration or a claim of equivalent science.
- Keep the platform modular and extensible, but avoid speculative features.

## 3. Approved technology direction

Backend foundation: Python 3.12 · Django 5.1 · GeoDjango ·
PostgreSQL/PostGIS · GDAL/Rasterio · Docker Compose · `uv`.

Frontend: **server-rendered Django templates** styled with Tailwind CSS and
Flowbite components, with Lucide icons. Apache ECharts (analytics) and MapLibre
GL (maps) are added when their phases begin. There is no React, Vite or Node
build step: Tailwind and Flowbite load from a CDN and the bespoke component
styling lives in `static/css/app.css`. (An earlier React + Vite + shadcn
prototype was removed in favour of this simpler stack.)

Any remaining Bootstrap/HTMX is legacy prototype UI. Migrate complete screens
or flows to the Tailwind/Flowbite templates; do not mix Bootstrap and Tailwind
styling within a single screen.

Planned when the relevant phase begins:

- Celery plus Redis for durable background ingestion and analysis jobs.
- S3-compatible object storage and Cloud-Optimized GeoTIFFs for production.
- A raster tile service and CDN/cache path for MapLibre visualization.

Not in the first upload/catalog release: raw-image photogrammetry, NodeODM,
distributed processing, public third-party API, AI crop diagnosis, billing,
or automatic agronomic prescriptions.

Do not add a planned dependency until its phase is being implemented and its
operational cost is documented.

## 4. Delivery phases

1. **Foundation:** organizations, memberships, farms, optional boundaries,
   surveys, optional flight metadata, product catalog, protected files.
2. **Reliable ingestion:** queued validation, metadata/checksum extraction,
   COG/thumbnail generation, retry/idempotency, upload status and audit trail.
3. **Map workspace:** authorized tiles, layer/legend controls, annotations,
   side-by-side survey comparison, mobile-friendly field review.
4. **Analysis:** terrain and index products only when source bands support
   them; zonal summaries; human-reviewed dry/wet/stress tags; reports.
5. **Scale:** resumable uploads, object storage, monitoring, quotas, API and
   integrations when proven necessary.

See `docs/product-roadmap.md` for scope, success measures, and growth gates.
See `docs/scaling-plan.md` before changing deployment or job architecture.

## 5. Commands

```bash
uv sync
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver
uv run pytest

docker compose -f .docker/compose.yml up --build
docker compose -f .docker/compose.yml run --rm web python manage.py migrate
docker compose -f .docker/compose.yml run --rm web pytest
```

The legacy processing model remains only in migration history so existing
databases can move products safely. It is not an active application domain.

## Agent checklist

- Confirm RTK is wired (`rtk gain`) before a bulky-command session (§0).
- Read this file, then the nested `AGENTS.md` for the area you touch (§1).
- State whether work affects current code, target architecture, or both.
- Keep business logic out of views, tasks, models, and templates (see
  `apps/AGENTS.md`).
- Enforce organization scope and preserve product provenance.
- Prefer small phase-aligned changes; do not implement future phases early.
- Report incomplete implementations and known limitations.
- Never claim tests passed unless actually executed.
