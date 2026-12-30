# apps/qc/AGENTS.md — Two-stage quality control

Read `apps/AGENTS.md` first.

- Owns `QCAssignment` (platform staff who may review an organization's
  products, per stage QC1/QC2) and `QCReview` (one recorded decision).
- `QCReview` is append-only. Never add an update or delete path; a correction
  is a new review in a later round.
- Assignments are granted and revoked only through `services.py`, which
  enforces staff-only. Revoke, never delete.
- Implemented: data model and assignment services. Planned: review services,
  queues, and the publication gate.
