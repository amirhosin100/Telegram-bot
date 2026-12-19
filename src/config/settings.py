import os

from dotenv import load_dotenv

from utils.database import build_database_url
from utils.env import env_bool, env_int_set

load_dotenv()


TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")

# One timezone for the whole project: PostgreSQL sessions, the bot containers and the
# "today" / "tomorrow" shortcuts in the task app all use it (IANA name).
TIMEZONE = os.environ.get("TIMEZONE", "Asia/Tehran")

# Telegram IDs promoted to admin automatically (see apps/account/middlewares.py)
ADMIN_IDS = env_int_set("ADMIN_IDS")


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
POSTGRES_DB = os.environ.get("POSTGRES_DB", "")
POSTGRES_USER = os.environ.get("POSTGRES_USER", "")
POSTGRES_PASSWORD = os.environ.get("POSTGRES_PASSWORD", "")
# "postgres" is the service name inside the Docker Compose network.
# For running outside Docker set POSTGRES_HOST=localhost.
POSTGRES_HOST = os.environ.get("POSTGRES_HOST", "postgres")
POSTGRES_PORT = int(os.environ.get("POSTGRES_PORT", "5432"))

DATABASE_URL = build_database_url(
    explicit_url=os.environ.get("DATABASE_URL"),
    username=POSTGRES_USER,
    password=POSTGRES_PASSWORD,
    host=POSTGRES_HOST,
    port=POSTGRES_PORT,
    database=POSTGRES_DB,
)

# Every connection (the bot and Alembic) starts its session in TIMEZONE.
DB_CONNECT_ARGS = {"server_settings": {"timezone": TIMEZONE}}

DB_ECHO = env_bool("DB_ECHO", False)
DB_POOL_SIZE = int(os.environ.get("DB_POOL_SIZE", "5"))
DB_MAX_OVERFLOW = int(os.environ.get("DB_MAX_OVERFLOW", "10"))
DB_POOL_TIMEOUT = int(os.environ.get("DB_POOL_TIMEOUT", "30"))
DB_POOL_RECYCLE = int(os.environ.get("DB_POOL_RECYCLE", "1800"))
