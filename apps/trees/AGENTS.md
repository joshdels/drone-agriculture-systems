# apps/trees/AGENTS.md — Tree inventory

Read `apps/AGENTS.md` first.

- `Tree` is the current per-farm point and active/inactive state.
- `TreeRevision` is append-only provenance: version, location, state, editor,
  reason, source product, and timestamp.
- Create and revise trees through `apps/trees/services.py`; never update a tree
  directly from a view, task, serializer, or template.
- Counts are derived from current tree rows. Do not make cached farm counters
  authoritative without an explicit reconciliation design.
- A source product must resolve through its survey to the same farm.
