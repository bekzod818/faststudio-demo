# syntax=docker/dockerfile:1
FROM python:3.12-slim AS app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

COPY --from=ghcr.io/astral-sh/uv:0.11.6 /uv /usr/local/bin/uv

WORKDIR /srv
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --frozen --no-dev --no-install-project
COPY alembic.ini ./
COPY migrations ./migrations
COPY src ./src
COPY docker/entrypoint.sh /usr/local/bin/silkroad-entrypoint
RUN uv sync --frozen --no-dev \
    && useradd --system --uid 10001 --home-dir /srv silkroad \
    && mkdir -p /data/uploads /data/seed-uploads /run/silkroad/keys \
    && chown -R silkroad /data /run/silkroad

ENV PATH=/srv/.venv/bin:$PATH
USER silkroad
EXPOSE 8000
ENTRYPOINT ["silkroad-entrypoint"]
# The app port is reachable only from Caddy on the internal network, so
# trusting X-Forwarded-For from any peer there is safe (docs/deploy.md).
CMD ["uvicorn", "silkroad.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips", "*", "--no-server-header"]
