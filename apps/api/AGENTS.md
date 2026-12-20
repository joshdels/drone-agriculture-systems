# apps/api/AGENTS.md — REST API

Read `apps/AGENTS.md` first.

- DRF endpoints live below `/api/`; serializers must not broaden query scope.
- Reuse `apps/core/access.py` for farm, flight, survey, product, and tree
  visibility. Never authorize using an object UUID alone.
- Authenticated users have scoped read access. Writes remain staff-only until
  named organization role policies and their isolation tests are implemented.
- Tree mutations must call `apps.trees.services`; revision history is
  append-only and read-only through the API.
