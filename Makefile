# MarketPulse developer commands. Run from the repo root.
PY ?= $(if $(wildcard .venv/bin/python),$(CURDIR)/.venv/bin/python,python3)

.PHONY: install dev-db dev-db-down migrate test demo backfill backtest embed evaluate demo-export web-install web-dev web-test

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

embed:  ## embed stored headlines/filings that have no vector yet (fastembed bge-small-en)
	cd backend && MODE=live $(PY) -m app.cli embed backfill

evaluate:  ## DESIGN §11 evaluation with LLM analysts and the critic comparison -> docs/EVALUATION.md
	cd backend && MODE=live $(PY) -m app.cli eval run --llm --critic --split all --out ../docs/EVALUATION.md

demo-export:  ## write the static demo data (fictional companies) for the public demo site
	cd backend && MODE=demo $(PY) -m app.cli export-demo --out ../web/public/demo

web-install:  ## install the dashboard's npm packages
	cd web && npm ci

web-dev:  ## dashboard on http://localhost:3000 (NEXT_PUBLIC_DEMO=1 for the demo data)
	cd web && npm run dev

web-test:  ## dashboard unit tests, typecheck and a demo build
	cd web && npm test && npm run typecheck && NEXT_PUBLIC_DEMO=1 npm run build
