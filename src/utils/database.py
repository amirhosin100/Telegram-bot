from sqlalchemy.engine import URL


def build_database_url(
    *,
    explicit_url: str | None,
    username: str,
    password: str,
    host: str,
    port: int,
    database: str,
) -> str:
    """Return an async (asyncpg) SQLAlchemy URL.

    ``explicit_url`` (the DATABASE_URL env var) wins over the individual parts.
    A plain ``postgresql://`` / ``postgres://`` URL is converted to asyncpg.
    """
    if explicit_url:
        for prefix in ("postgresql://", "postgres://"):
            if explicit_url.startswith(prefix):
                return "postgresql+asyncpg://" + explicit_url[len(prefix):]
        return explicit_url

    return URL.create(
        drivername="postgresql+asyncpg",
        username=username,
        password=password,
        host=host,
        port=port,
        database=database,
    ).render_as_string(hide_password=False)
