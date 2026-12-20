.PHONY: help install setup migrate migrations superuser dev-user seed-demo run test check \
	docker-up docker-down docker-migrate docker-test

UV := uv
MANAGE := $(UV) run --frozen python manage.py
COMPOSE := docker compose -f .docker/compose.yml

help: ## Show the available commands
	@awk 'BEGIN {FS = ":.*## "; printf "Usage: make <target>\n\n"} /^[a-zA-Z_-]+:.*## / {printf "  %-16s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

install: ## Install the locked Python dependencies with uv
	$(UV) sync --frozen

setup: install migrate ## Install dependencies and apply database migrations

migrate: ## Apply database migrations
	$(MANAGE) migrate

migrations: ## Create migrations after model changes
	$(MANAGE) makemigrations

superuser: ## Create a Django superuser
	$(MANAGE) createsuperuser

dev-user: ## Create/reset the documented DEBUG-only development login
	$(MANAGE) create_dev_user --reset

seed-demo: ## Seed three farms with GeoTIFFs, trees, and flight tracks
	$(MANAGE) seed_demo_data

run: ## Create the dev login and start Django
	$(MANAGE) create_dev_user
	$(MANAGE) runserver

test: ## Run the test suite
	$(UV) run --frozen pytest

check: ## Run Django's system checks
	$(MANAGE) check

docker-up: ## Build and start the Docker Compose stack
	$(COMPOSE) up --build

docker-down: ## Stop the Docker Compose stack
	$(COMPOSE) down

docker-migrate: ## Apply migrations in Docker Compose
	$(COMPOSE) run --rm web python manage.py migrate

docker-test: ## Run tests in Docker Compose
	$(COMPOSE) run --rm web pytest
