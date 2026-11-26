SHELL := /bin/bash
COMPOSE := sudo docker compose --profile core
RUN := set -a; . ./.env; set +a; uv run
.PHONY: env up bootstrap doctor cdc-up cdc-down down lint test itest data build demo
env:
	uv run python scripts/make_env.py
up: env
	$(COMPOSE) up -d
	$(MAKE) bootstrap
bootstrap:
	$(RUN) python scripts/bootstrap.py
doctor:
	$(RUN) python scripts/doctor.py
cdc-up:
	sudo docker compose --profile core --profile cdc up -d
cdc-down:
	sudo docker compose --profile core --profile cdc stop redpanda debezium
down:
	sudo docker compose --profile core --profile cdc down
lint:
	uv run ruff check .
test: lint
	uv run pytest -q
itest:
	$(RUN) pytest -q -m integration
data:
	uv run python -m generator.sources data/landing data/truth
build:
	uv run python -m lakehouse.cli build
demo: data build
	uv run python -m lakehouse.cli questions
