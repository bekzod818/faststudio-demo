# syntax=docker/dockerfile:1
FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

COPY --from=ghcr.io/astral-sh/uv:0.11.6@sha256:b1e699368d24c57cda93c338a57a8c5a119009ba809305cc8e86986d4a006754 /uv /usr/local/bin/uv

WORKDIR /srv
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --frozen --no-dev --no-install-project
COPY alembic.ini ./
COPY migrations ./migrations
COPY src ./src
COPY docker/entrypoint.sh /usr/local/bin/silkroad-entrypoint
RUN uv sync --frozen --no-dev \
    && useradd --system --uid 10001 --home-dir /srv silkroad \
    && mkdir -p /data/uploads /data/seed-uploads /run/silkroad/keys /run/silkroad/db-keys \
    && chown -R silkroad /data /run/silkroad

ENV PATH=/srv/.venv/bin:$PATH
USER silkroad
EXPOSE 8000
ENTRYPOINT ["silkroad-entrypoint"]
# X-Forwarded-For is trusted only from FORWARDED_ALLOW_IPS (compose sets
# Caddy's subnet; uvicorn's default is 127.0.0.1 only).
CMD ["uvicorn", "silkroad.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--no-server-header"]
