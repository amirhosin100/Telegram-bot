# AMIR BOT
My personal Telegram bot.

### Dependeices
1. python
2. uv

#### if you don't have uv install it
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### Environment variables
- TELEGRAM_TOKEN (Your Telegram token that got from BotFather)
- ADMIN_IDS (Optional. Comma-separated Telegram IDs that are automatically made admin, e.g. `123456789,987654321`)
- TIMEZONE (Optional. IANA timezone for PostgreSQL, the containers and the bot. Default: `Asia/Tehran`)

### Run
```bash
uv sync --locked
source .venv/bin/activate
python ./src/main.py
```

### Run with Docker Compose

Set `TELEGRAM_TOKEN` in `.env`, then run:

```bash
make build
make up
make logs
```

The Compose setup starts the bot and PostgreSQL 18 on a private Docker network. The database is reachable by the bot at host `postgres`, port `5432`. Use `make down` to stop the services. PostgreSQL data is kept in the `postgres_data` named volume.
