# Deploying to a VPS

This guide runs the demo on one small Linux server with a domain name. Caddy
gets the HTTPS certificate on its own.

**Sizing:** 1 vCPU, 1 GB RAM and 10 GB of disk are enough. The database is
about 25 MB, the images about 10 MB, and each reset makes one copy for under a
second.

## 1. Prepare the server

- A fresh Ubuntu 24.04 (or any Linux with Docker Engine 24+ and the Compose
  plugin). Install Docker from Docker's own repository.
- DNS: an `A` record (and `AAAA` for IPv6) pointing your domain, for example
  `demo.example.org`, at the server.
- Firewall: allow 22, 80 and 443 (TCP) and 443 (UDP, for HTTP/3). Nothing else
  needs to be reachable. PostgreSQL and the app are not published.

## 2. Run it

```bash
git clone https://github.com/bekzod818/faststudio-demo.git
cd faststudio-demo
echo "SILKROAD_DOMAIN=demo.example.org" > .env
docker compose up -d --build --wait
```

The first start takes about a minute: it builds the image, generates the
secrets and seeds the template. Then open `https://demo.example.org/`.

What runs:

| Service | Role |
|---|---|
| `keys` | Generates `FASTSTUDIO_SECRET_KEY` and the database passwords once, into the `keys` (app) and `db_keys` (PostgreSQL, init, reset) volumes, then exits |
| `postgres` | PostgreSQL 17. Its first start creates the roles `silkroad_reset` and `silkroad_app` (`docker/postgres/10-roles.sh`) |
| `init` | Builds the template and the live database if they are missing or outdated ([reset.md](reset.md)), then exits |
| `app` | FastAPI and FastStudio under uvicorn: one worker, non-root, read-only root filesystem, all capabilities dropped |
| `reset` | Resets the data every 30 minutes |
| `caddy` | HTTPS (Let's Encrypt), HSTS, a 2 MB body limit and body timeouts, and proxying to `app:8000` over the `edge` network |

## 3. Operate

```bash
docker compose ps                                   # health
docker compose logs -f app reset                    # logs
docker compose exec reset silkroad-entrypoint python -m silkroad.reset reset   # reset now
```

**Upgrade.** Run `git pull && docker compose up -d --build --wait`. If the new
version brings a migration or a new seed, `init` rebuilds the template on its
own.

**Backups.** None are needed. The data is generated, and the only state worth
keeping is the two key volumes. Remove volumes only together: `docker compose
down -v` removes all of them. If you remove `keys` or `db_keys` alone, the
generated passwords no longer match the roles stored in `pgdata`.

**Secrets.** Nothing secret is in the repository or in `.env`. To rotate all
secrets, run `docker compose down -v` and then `docker compose up -d --wait`.
This signs everyone out, which a reset does anyway.

## Settings

Put these in `.env` next to `compose.yaml`. All of them are optional except
`SILKROAD_DOMAIN` on a server.

| Variable | Default | Meaning |
|---|---|---|
| `SILKROAD_DOMAIN` | `localhost` | Site address for Caddy and its certificate |
| `SILKROAD_HTTP_PORT` / `SILKROAD_HTTPS_PORT` | `80` / `443` | Host ports, for example `8080`/`8443` for a local run |
| `SILKROAD_RESET_INTERVAL_MINUTES` | `30` | Reset period |
| `SILKROAD_WRITE_LIMIT` / `SILKROAD_WRITE_WINDOW_SECONDS` | `60` / `600` | Writes per client IP per window |
| `SILKROAD_EXPORT_LIMIT` | `10` | Exports per client IP per window |
| `SILKROAD_EDGE_SUBNET` | `172.30.89.0/28` | Private subnet between Caddy and the app; change it only if it collides with one of yours |
| `SILKROAD_CADDY_IP` | `172.30.89.10` | Caddy's address in that subnet, the only one the app trusts for `X-Forwarded-For`; change it together with the subnet |
| `SILKROAD_UPLOAD_QUOTA_BYTES` | `209715200` | Total size of uploaded files (200 MiB) |

The app and the reset job read the same interval, so the landing page's banner
and next-reset time always match the reset loop.

## Client addresses

The rate limits work only if Caddy sees each visitor's real address. Check it
after the first deployment: sign in from your own machine with a wrong
password, then run

```bash
docker compose exec postgres psql -U postgres -d silkroad -Atc \
  "SELECT client FROM faststudio_audit_event ORDER BY id DESC LIMIT 1"
```

It must print your public address. If it prints a `172.x` or `fd..` address
(Docker's bridge gateway), Docker's userland proxy is in the way, usually for
IPv6. Set this in `/etc/docker/daemon.json`, then restart Docker and the
stack:

```json
{ "userland-proxy": false, "ip6tables": true }
```

(With Docker 27 and newer, `ip6tables` is already on.) The audit log's admin
page does not show addresses, so use `psql` as above.

## Running locally

`docker compose up --build --wait` serves `https://localhost/` with a
certificate from Caddy's local CA. Your browser warns once; accept it, or run
`docker compose exec caddy caddy trust`. If ports 80 and 443 are taken, set
`SILKROAD_HTTP_PORT=8080` and `SILKROAD_HTTPS_PORT=8443` and open
`https://localhost:8443/`.

## Optional: a SELECT-only viewer instance

For extra assurance you can run a second, read-only copy of the demo, for
example at `view.demo.example.org`. It connects as a role that cannot change
the domain data at all, even through a bug in the demo or in FastStudio.

FastStudio still writes a few rows when someone signs in, so this role needs:

- `SELECT` on every table;
- `INSERT`, `UPDATE` and `DELETE` on `faststudio_session` (sign-in and sign-out);
- `UPDATE (last_login)` on `faststudio_user`;
- `INSERT` on `faststudio_audit_event` (only written on changes, so it stays
  empty);
- `USAGE` on the sequences of those tables.

Sketch, run as `silkroad_reset` against the template before locking it (that
is, as an extra step in `reset.init`), so that every reset copies the grants:

```sql
CREATE ROLE silkroad_readonly LOGIN PASSWORD '...';   -- from a generated key file
GRANT CONNECT ON DATABASE silkroad_template TO silkroad_readonly;
GRANT USAGE ON SCHEMA public TO silkroad_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO silkroad_readonly;
GRANT INSERT, UPDATE, DELETE ON faststudio_session TO silkroad_readonly;
GRANT UPDATE (last_login) ON faststudio_user TO silkroad_readonly;
GRANT INSERT ON faststudio_audit_event TO silkroad_readonly;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO silkroad_readonly;
```

The instance is a second `app` service with `SILKROAD_DATABASE_URL` pointing at
this role, behind a second Caddy site. Writes then fail in the database with a
permission error (FastStudio answers 500), so pair it with a viewer-only login.

This instance is **not** part of the default stack and is not covered by the
tests. Check the table names against your FastStudio version
(`\dt faststudio_*` in `psql`) before you use the grants above.
