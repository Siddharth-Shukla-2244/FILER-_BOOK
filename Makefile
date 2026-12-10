.PHONY: install frontend-install frontend-build frontend-dev frontend-test venv lock setup migrate mg cs run rn import fetch seed seed-clear test shell check collectstatic clean up down logs psql reset-db help

# ------------------------
# Variables
# ------------------------
UV              := uv
PYTHON          := $(UV) run python
MANAGE          := $(UV) run python manage.py

PROJECT_NAME    := config
APP_NAME        := books
PORT            ?= 8000
COMPOSE_FILE    := docker-compose.yml
DB_SERVICE      := db

# ------------------------
# Setup
# ------------------------

## Install dependencies from pyproject.toml + uv.lock
install:
	$(UV) sync
	npm ci --prefix frontend

## Install React dependencies from the npm lockfile
frontend-install:
	npm ci --prefix frontend

## Build the React app for Django and WhiteNoise
frontend-build:
	npm run build --prefix frontend

## React development server with hot reload (run Django separately)
frontend-dev:
	npm run dev --prefix frontend

## Run frontend browser tests (install Chromium with npx playwright install chromium first)
frontend-test:
	npm test --prefix frontend

## Create virtual environment (optional; `make install` does this too)
venv:
	$(UV) venv

## Re-resolve uv.lock and re-export requirements.txt (after editing pyproject.toml)
lock:
	$(UV) lock
	$(UV) export --frozen --no-hashes --no-emit-project -o requirements.txt

## First-time setup: .env, dependencies, database, tables, books
setup:
	@test -f .env || (cp .env.example .env && echo "Created .env from .env.example")
	$(MAKE) install
	$(MAKE) up
	$(MAKE) migrate
	$(MAKE) import
	@echo ""
	@echo "Setup complete. Start the app with: make rn"
	@echo "Optional demo ratings for recommendations: make seed"

# ------------------------
# Django
# ------------------------

## Apply migrations only
migrate:
	$(MANAGE) migrate

## Make migrations and migrate
mg:
	$(MANAGE) makemigrations
	$(MANAGE) migrate

## Create superuser (for /admin/)
cs:
	$(MANAGE) createsuperuser

## Run development server
run: frontend-build
	$(MANAGE) runserver $(PORT)

rn: run

## Open a Django shell
shell:
	$(MANAGE) shell

## Run Django system checks
check:
	$(MANAGE) check

## Run the test suite (needs the database: make up)
test:
	$(MANAGE) test

## Collect static files (production)
collectstatic: frontend-build
	$(MANAGE) collectstatic --noinput

## Clean up pycache files
clean:
	find . -name __pycache__ -type d -not -path "./.venv/*" -not -path "./venv/*" -prune -exec rm -rf {} +

# ------------------------
# Catalogue data
# ------------------------

## Load books from the bundled Open Library snapshot (safe to re-run)
import:
	$(MANAGE) import_books

## Refresh the snapshot from Open Library, then load it
fetch:
	$(MANAGE) import_books --fetch

## Create synthetic demo readers + ratings (development only)
seed:
	$(MANAGE) seed_demo_ratings

## Remove the demo readers and their ratings
seed-clear:
	$(MANAGE) seed_demo_ratings --clear

# ------------------------
# Docker (PostgreSQL on 127.0.0.1:5434)
# ------------------------

## Start the database and wait until it accepts connections
up:
	docker compose -f $(COMPOSE_FILE) up -d --wait

## Stop the database (data is kept in the filer_pgdata volume)
down:
	docker compose -f $(COMPOSE_FILE) down

## Show database logs
logs:
	docker compose -f $(COMPOSE_FILE) logs -f $(DB_SERVICE)

## Open a psql prompt in the database container
psql:
	docker compose -f $(COMPOSE_FILE) exec $(DB_SERVICE) psql -U filer -d filer

## DANGER: delete the database volume and all data, then start an empty database
reset-db:
	@printf "This deletes ALL data in the local filer database. Type 'yes' to continue: " && read answer && [ "$$answer" = "yes" ]
	docker compose -f $(COMPOSE_FILE) down -v
	$(MAKE) up

# ------------------------
# Help Command
# ------------------------

help:
	@echo ""
	@echo "Available commands:"
	@echo "  make setup          First-time setup (.env, Python + React dependencies, database, migrate, import books)"
	@echo "  make install        Install Python and React dependencies"
	@echo "  make frontend-dev   React hot reload on http://127.0.0.1:5173 (Django must be running)"
	@echo "  make frontend-build Build React assets for Django"
	@echo "  make frontend-test  Run frontend browser tests"
	@echo "  make lock           Update uv.lock and requirements.txt"
	@echo ""
	@echo "  make rn             Run dev server on port $(PORT) (alias for 'make run'; PORT=8010 to change)"
	@echo "  make mg             Make migrations & migrate"
	@echo "  make migrate        Apply migrations only"
	@echo "  make cs             Create superuser"
	@echo "  make test           Run tests"
	@echo "  make shell          Django shell"
	@echo "  make check          Django system checks"
	@echo "  make clean          Remove __pycache__ folders"
	@echo ""
	@echo "  Catalogue data:"
	@echo "  make import         Load books from the bundled snapshot"
	@echo "  make fetch          Refresh the snapshot from Open Library and load it"
	@echo "  make seed           Create demo readers and ratings (development only)"
	@echo "  make seed-clear     Remove demo readers and ratings"
	@echo ""
	@echo "  Database (Docker):"
	@echo "  make up             Start PostgreSQL"
	@echo "  make down           Stop PostgreSQL (keeps data)"
	@echo "  make logs           Tail database logs"
	@echo "  make psql           Open a psql prompt"
	@echo "  make reset-db       Delete all local data and start empty (asks first)"
	@echo ""
