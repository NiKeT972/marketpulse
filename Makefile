# MarketPulse developer commands. Run from the repo root.
PY ?= $(if $(wildcard .venv/bin/python),$(CURDIR)/.venv/bin/python,python3)

.PHONY: install dev-db dev-db-down migrate test demo backfill backtest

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

backfill:  ## live price history since 2019 for the watchlist and India VIX, with DQ checks
	cd backend && MODE=live $(PY) -m app.cli etl backfill --since 2019-01-01

backtest:  ## rolling volatility backtest for every eligible ticker -> docs/EVALUATION.md
	cd backend && MODE=live $(PY) -m app.cli forecast backtest --out ../docs/EVALUATION.md
