# Django application image. The server-rendered frontend uses CDN-hosted
# Tailwind/Flowbite/MapLibre assets and requires no Node build stage.
# GeoDjango loads GDAL/GEOS/PROJ from the operating system; Rasterio and Fiona
# provide their own Python-side geospatial wheels.
FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH

RUN apt-get update && apt-get install -y --no-install-recommends \
        binutils \
        libproj-dev \
        gdal-bin \
        libgdal-dev \
        libgeos-dev \
        postgresql-client \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.5.11 /uv /uvx /bin/

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --inexact

COPY . .

# Render injects $PORT at runtime; 8000 is the plain-`docker run` default.
EXPOSE 8000

# Production default: migrate, collectstatic, then gunicorn. The dev compose
# overrides this command with `runserver`.
CMD ["/app/.docker/start.sh"]
