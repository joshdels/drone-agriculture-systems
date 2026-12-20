# Installation

## Docker development

Prerequisites: Docker and Docker Compose.

```bash
cp .env.example .env
# Set a long, random DJANGO_SECRET_KEY before shared or production use.
docker compose -f .docker/compose.yml up --build
docker compose -f .docker/compose.yml run --rm web python manage.py createsuperuser
```

The development stack also creates the DEBUG-only account documented in the
README from `DEV_USER_USERNAME` and `DEV_USER_PASSWORD`.

The development stack contains PostgreSQL/PostGIS and Django. Named volumes
persist database and media files. The multi-stage application image compiles
the React frontend and copies its versioned assets into Django's static tree;
there is no separate frontend deployment. Future Celery/Redis and tile services
should be added only with their roadmap phase.

## Local development with uv

Prerequisites:

- Python 3.12
- `uv`
- PostgreSQL with PostGIS
- system GDAL, GEOS, and PROJ libraries

On Debian/Ubuntu:

```bash
sudo apt-get install gdal-bin libgdal-dev libgeos-dev libproj-dev postgresql-client
```

Create the database:

```sql
CREATE USER drone WITH PASSWORD 'drone';
CREATE DATABASE drone_agri OWNER drone;
\c drone_agri
CREATE EXTENSION postgis;
```

Then configure and run:

```bash
uv sync
npm --prefix frontend ci
npm --prefix frontend run build
cp .env.example .env
# For a host PostgreSQL server, set POSTGRES_HOST=localhost.
uv run python manage.py migrate
uv run python manage.py seed_demo_data
uv run python manage.py createsuperuser
uv run python manage.py runserver
```

Re-run `make frontend-build` after frontend changes. For fast UI iteration,
`make frontend-dev` starts Vite, but production and Docker always use the
compiled static output served with Django.

GeoDjango loads system geospatial libraries. Rasterio and Fiona provide their
Python-side raster/vector functionality; this project deliberately does not
install the fragile Python `GDAL` binding package.

## Checks

```bash
uv run python manage.py check
uv run pytest
docker compose -f .docker/compose.yml config --quiet
```
