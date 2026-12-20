# apps/flights/AGENTS.md — Flights

Read `apps/AGENTS.md` first.

- Owns `Flight`, `FlightImage`, and ordered `FlightTrackPoint` GPS samples. A
  `Flight` is a **top-level** capture event,
  not nested under one farm: it relates to `Farm` many-to-many and carries its
  own optional `coverage` footprint. A survey may reference a flight; a flight
  is optional.
- Visibility: a manager sees a flight only if it covers at least one farm they
  can see, and must see **only** the covered farms they are allowed to —
  a flight touching an unassigned farm must not reveal that farm's name.
  Use `visible_flights` / `visible_flight_catalog`; never leak unassigned farm
  names in list, map, or detail.
- `services.py` holds image ingestion (validate type/size, store under a
  UUID key, extract EXIF after the file is on disk), coverage ingestion, and
  tenant-scoped coverage and flight-track vector-tile builders.
- Image/coverage uploads follow the same rules as farm boundaries: temp file,
  no filename-as-path, normalize to EPSG:4326, report invalid input.
