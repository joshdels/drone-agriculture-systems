# Dev agent orchestration

Role-specialized Claude Code subagents that help **build and maintain** this
Django/GeoDjango app. They are a development-time workflow, **not** a product
feature — nothing here runs inside the shipped app, and nothing adds a runtime
dependency (consistent with `AGENTS.md`: no speculative features, phase
discipline).

## The team

| Agent | Role | Writes code? |
|-------|------|:---:|
| `planner` | Turns a request/bug into a small, phase-aligned plan | no |
| `developer` | Implements the plan (models, services, views, templates, migrations) | yes |
| `tester` | Writes and **runs** the pytest suite, reports real results | yes (tests) |
| `cybersec` | Security + tenancy review, ranked findings | no |
| `db-manager` | Migration safety, constraints, indexes, integrity | no |
| `gis-scientist` | Geospatial/remote-sensing correctness (CRS, bands, COG, indices); can inspect rasters via GDAL/QGIS | no |
| `e2e-feedback` | Drives the running app as a user; UX/a11y/flow feedback | no |
| `docs-writer` | Keeps `docs/` honest after architecture/domain changes | docs only |

## How they coordinate (lead-orchestrated)

The **main session is the orchestrator** — there is no separate "orchestrator"
agent. You (the lead) read the task and delegate in roughly this order,
skipping steps that don't apply:

```
request
  │
  ├─▶ planner        → plan + phase check
  │
  ├─▶ developer      → implement the plan
  │
  ├─▶ tester         → run the suite (parallel with the reviews below)
  ├─▶ cybersec       → security + tenancy pass
  ├─▶ db-manager     → migration / schema review   (only if models changed)
  ├─▶ gis-scientist  → geospatial / science review (only if raster/analysis/CRS touched)
  │
  ├─▶ developer      → apply fixes from the reviews
  │
  ├─▶ e2e-feedback   → user-level walkthrough of the touched journeys
  │
  └─▶ docs-writer    → update docs/ if architecture or domain behaviour changed
```

`tester`, `cybersec`, `db-manager`, and `gis-scientist` are read-light and
independent — run whichever apply in parallel once `developer` reports back,
then loop fixes through `developer` again. `gis-scientist` is the specialist
for anything touching rasters, CRS, bands, COG/thumbnails, indices, or
analysis; skip it for plain CRUD/UI work. `docs-writer` runs last, only when
the change alters architecture or domain behaviour. Reviewers (`planner`, `cybersec`, `db-manager`,
`gis-scientist`, `e2e-feedback`) never merge or declare work done on their own;
those calls stay with the human.

## Invoking

Delegate with the Task/Agent tool using the agent's `name`, e.g. "use the
`planner` subagent to plan X", then "use the `developer` subagent to build it".
Each agent re-reads the relevant `AGENTS.md` files itself, so give it the task,
not the rules.

## Conventions every agent inherits

- Root `AGENTS.md` + the nearest nested `AGENTS.md` are authoritative.
- Business logic in `apps/<app>/services.py`; thin views/tasks.
- Deny-by-default, organization-scoped auth; preserve provenance and immutable
  originals; migration ships with its model change.
- Prefer Bash for bulky output so RTK compresses it (`.claude/skills/rtk-tokens`).
- Never claim tests passed without running them; report limitations honestly.
- Don't implement future phases or add planned dependencies early.
