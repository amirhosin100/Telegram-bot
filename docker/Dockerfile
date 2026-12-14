FROM ghcr.io/astral-sh/uv:latest AS uv

FROM python:3.13

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

COPY --from=uv /uv /uvx /bin/

# Copy dependency metadata first so dependency layers can be cached.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Application source is the only project code copied into the image.
COPY src/ ./src/

CMD ["/app/.venv/bin/python", "src/main.py"]
