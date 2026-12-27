# Agent tooling and routing

> Developer workflow only. Graphify and RTK are not application dependencies,
> are not imported by Django, and must not be added to `pyproject.toml`, the
> production image, or the deployment architecture.

Use two complementary tools to keep agent work focused:

- **Graphify** is the repository map. Query it before broad codebase searches
  to retrieve relevant files, relationships, and architectural context.
- **RTK (Rust Token Killer)** condenses noisy shell output before an agent reads
  it. Its reported reduction is a reduction in shell-output tokens, not an
  equivalent reduction in total model usage or cost.

Neither tool changes authorization, product provenance, tests, or Django's
role as the system of record.

## Install and verify

Install the tools in the developer account, outside this repository. Follow
the current upstream installation instructions and verify the executable
before enabling an integration:

```bash
graphify --help
rtk --version
rtk init -g --codex
rtk init --show
rtk telemetry status
```

RTK telemetry is opt-in. Keep it disabled unless the developer explicitly
chooses otherwise. Codex setup writes user-level instructions and hooks; it
does not make RTK a project runtime dependency.

## Routing workflow

1. Read `AGENTS.md` and identify whether the request affects current code,
   target architecture, or both.
2. If `graphify-out/graph.json` exists, query it before scanning the tree:

   ```bash
   graphify query "Where is farm visibility enforced?" --budget 1500
   graphify path "visible_farms" "Flight"
   graphify explain "ProductAsset"
   ```

3. If the graph is absent, build it once with `graphify .`. After code or docs
   change, refresh incrementally with `graphify . --update`; use a full rebuild
   only when the graph is missing or intentionally being replaced.
4. Confirm graph findings against the referenced source before editing.
   Graph edges help route investigation; they do not override source code,
   tests, or `AGENTS.md`.
5. Run normal shell commands. The Codex RTK hook compacts supported output.
   Batch related read-only checks when that keeps the result understandable.
6. Use `rtk bypass <command>` only when compact output is unusable: expected
   content is empty, the content contradicts the exit status, or it is garbled.
   A failing command is not by itself a reason to bypass RTK.
7. Make the smallest phase-aligned change, then run proportionate tests and
   report exactly what was executed.

## Delegating to subagents

Delegate only independent work that benefits from parallel context, such as a
bounded documentation audit, a test review, or investigation of separate
domains. Do not delegate a small linear edit, a decision that needs one shared
context, or several tasks that would modify the same files.

Every task packet should include:

- the concrete outcome and whether it concerns current code, target
  architecture, or both;
- the requirement to read `AGENTS.md` and applicable tool instructions first;
- an explicit file allowlist and exclusive ownership of those files;
- relevant domain, authorization, provenance, and phase boundaries;
- required verification commands and an instruction not to claim unrun tests;
- a concise return contract: files changed, checks run, limitations, and
  blockers.

The coordinating agent owns integration. It should inspect every subagent
change, resolve contradictions, run repository-level verification, and avoid
passing full conversation history when a small task packet is sufficient.

## Agent roster

> Developer workflow only. These subagents are not application dependencies,
> and nothing here runs inside the shipped product.

The project defines eight role agents in `.claude/agents/`.
[`.claude/agents/README.md`](../.claude/agents/README.md) is the authoritative
source for the roster and orchestration flow; if this summary disagrees with
it, follow the README.

| Agent | Role | Writes |
|-------|------|--------|
| `planner` | Turns a request or bug into a small, phase-aligned plan | Nothing (read-only) |
| `developer` | Implements the plan, including migrations, and applies review fixes | Application code |
| `tester` | Writes and runs the pytest suite and reports actual results | Tests |
| `cybersec` | Reviews security and tenancy, with findings ranked by severity | Nothing (read-only reviewer) |
| `db-manager` | Reviews migration safety, constraints, indexes, and integrity | Nothing (read-only reviewer) |
| `gis-scientist` | Reviews geospatial and remote-sensing correctness | Nothing (read-only reviewer) |
| `e2e-feedback` | Exercises the running app as a user and reports UX and accessibility issues | Nothing (read-only reviewer) |
| `docs-writer` | Keeps documentation accurate after architecture or domain changes | Docs only |

The main session is the orchestrator; there is no separate orchestrator agent.
It routes work in this order, skipping steps that do not apply:

```
planner
  -> developer
  -> tester | cybersec | db-manager | gis-scientist   (in parallel)
  -> developer (apply fixes)
  -> e2e-feedback
  -> docs-writer
```

Reviewers report findings; they never merge or approve on their own. Those
decisions stay with the human.

Use `gis-scientist` for anything touching rasters, CRS, bands, COG or
thumbnails, indices, or analysis. It can inspect real rasters with
GDAL/Rasterio and, when a QGIS MCP server is connected, the QGIS MCP tools.
Skip it for plain CRUD or UI work.

## Cache, privacy, and repository hygiene

Generated knowledge graphs and local RTK state are ignored by Git:

```gitignore
graphify-out/
.rtk/
```

Do not commit these caches, RTK history, local tool configuration, `.env`
files, credentials, logs, media, farm imagery, or extracted customer data.
Before building or updating a graph, review the detected corpus and sensitive
file exclusions. Graph only repository material that is safe for developer
tool processing; never add ignored uploads or production data to improve
retrieval.

The shared graph may become stale. Refresh it after meaningful code or
documentation changes, and discard/rebuild it if integrity checks report an
incomplete or corrupt graph.

## Measuring usefulness

Use RTK's local reports to check whether the integration is helping rather
than assuming advertised savings apply to this repository:

```bash
rtk gain
rtk discover
rtk session
```

Review missed commands and low-value filters before adding configuration.
Never sacrifice complete failure diagnostics, security evidence, or test
correctness for smaller output. Graphify's report and cost data can similarly
show whether graph queries are reducing repeated repository scans.
