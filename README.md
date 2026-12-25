# Silk Road Market: FastStudio demo

The official live demo of [FastStudio](https://github.com/bekzod818/faststudio),
a modern admin studio for FastAPI and SQLAlchemy 2.0: a marketplace for Uzbek
handicrafts that uses every FastStudio 1.0 feature through its public API.

Work in progress. The full README (live demo link, credentials, feature map,
one-command local run and deployment guide) lands with the last milestone.

## Development

```bash
uv sync
docker compose -f compose.test.yaml up -d --wait   # PostgreSQL for tests
uv run pytest
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

## License

MIT, see [LICENSE](LICENSE).
