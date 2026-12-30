#!/usr/bin/env sh
# Production entrypoint used by the Render blueprint (and any container host).
# Applies migrations, collects static, then serves via gunicorn.
#
# DATABASE_URL (Neon PostGIS) and the DJANGO_* vars must be present in the
# environment. PostGIS must already be enabled on the database:
#   CREATE EXTENSION IF NOT EXISTS postgis;
set -eu

: "${DJANGO_SETTINGS_MODULE:=config.settings.production}"
export DJANGO_SETTINGS_MODULE

# Render injects $PORT; default to 8000 for a plain `docker run`.
PORT="${PORT:-8000}"
WEB_CONCURRENCY="${WEB_CONCURRENCY:-3}"

echo "==> Applying database migrations"
python manage.py migrate --noinput

# Idempotent: hashes only originals that have no asset record yet.
echo "==> Registering original product assets"
python manage.py backfill_assets

echo "==> Collecting static files"
python manage.py collectstatic --noinput

# Optional demo seed for non-production containers (SEED_DEMO_DATA=true). The
# command refuses to run with DEBUG off, so never enable it in production.
if [ "${SEED_DEMO_DATA:-false}" = "true" ]; then
  echo "==> Seeding demo data (skips if already present)"
  python manage.py seed_demo_data --skip-if-exists
fi

echo "==> Starting gunicorn on :${PORT} (${WEB_CONCURRENCY} workers)"
exec gunicorn config.wsgi:application \
  --bind "0.0.0.0:${PORT}" \
  --workers "${WEB_CONCURRENCY}" \
  --timeout "${GUNICORN_TIMEOUT:-120}" \
  --access-logfile - \
  --error-logfile -
