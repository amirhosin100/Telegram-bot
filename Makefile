.PHONY: build up down restart logs ps shell db-shell migration migrate downgrade db-history db-current

ALEMBIC = docker compose -f docker/compose.yaml --env-file .env exec bot /app/.venv/bin/alembic -c src/database/alembic.ini

build:
	docker compose -f docker/compose.yaml --env-file .env build 

up:
	docker compose -f docker/compose.yaml --env-file .env up 

down:
	docker compose -f docker/compose.yaml --env-file .env down

restart:
	docker compose -f docker/compose.yaml --env-file .env restart

logs:
	docker compose -f docker/compose.yaml --env-file .env logs -f

ps:
	docker compose -f docker/compose.yaml --env-file .env ps

shell:
	docker compose -f docker/compose.yaml exec bot sh

db-shell:
	docker compose -f docker/compose.yaml exec postgres sh -c 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'

# Usage: make migration m="add users table"
migration:
	$(ALEMBIC) revision --autogenerate -m "$(m)"

migrate:
	$(ALEMBIC) upgrade head

downgrade:
	$(ALEMBIC) downgrade -1

db-history:
	$(ALEMBIC) history --verbose

db-current:
	$(ALEMBIC) current
