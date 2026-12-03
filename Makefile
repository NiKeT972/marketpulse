# MarketPulse developer commands. Run from the repo root.
PY ?= $(if $(wildcard .venv/bin/python),$(CURDIR)/.venv/bin/python,python3)

.PHONY: install dev-db dev-db-down migrate test demo

install:  ## create .venv and install the backend with dev extras
	python3 -m venv .venv
	.venv/bin/pip install -e "backend[dev]"

dev-db:  ## start local Postgres + pgvector and migrate both databases
	docker compose up -d --wait db
	cd backend && $(PY) -m app.cli db upgrade
	cd backend && DATABASE_URL=postgresql+psycopg://marketpulse:marketpulse@localhost:5432/marketpulse_test $(PY) -m app.cli db upgrade

dev-db-down:
	docker compose down

migrate:  ## apply Alembic migrations to DATABASE_URL
	cd backend && $(PY) -m app.cli db upgrade

test:  ## run pytest (needs `make dev-db` for the database tests)
	cd backend && $(PY) -m pytest -q

demo:  ## one demo post-close run with the four fictional companies
	cd backend && $(PY) -m app.cli run --type post_close --demo
