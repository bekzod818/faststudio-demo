# Deploying the demo

> **Status: not deployed.** Nothing described here has been deployed, bought
> or configured. The hosting provider and the domain are **open decisions
> for the maintainer**; `demo.example.org` below is a placeholder.

This guide runs the Silk Road Market demo on FastStudio 1.1 in public, on
any provider that gives you one Linux machine with Docker. It covers what
the demo itself adds. For FastStudio's own options it links to the
FastStudio documentation (pinned to the release the demo uses, 1.1.1)
instead of repeating it.

## 1. What runs

`docker compose up` starts the whole stack from `compose.yaml`:

| Service | Role |
|---|---|
| `keys` | Generates `FASTSTUDIO_SECRET_KEY` and the database passwords once, into the `keys` (app) and `db_keys` (PostgreSQL, init, reset) volumes, then exits |
| `postgres` | PostgreSQL 17, not published to the host. Its first start creates the roles `silkroad_reset` and `silkroad_app` (`docker/postgres/10-roles.sh`) |
| `init` | Builds the seeded template database and the live database if they are missing or outdated ([reset.md](reset.md)), then exits |
| `app` | FastAPI and FastStudio under uvicorn: **one worker**, non-root, read-only root filesystem, all capabilities dropped, reachable only through Caddy |
| `reset` | Restores the data and the uploads every 30 minutes |
| `caddy` | HTTPS (ACME), HSTS, a 2 MB body limit, body timeouts, and the reverse proxy to `app:8000` over the private `edge` network |

The app runs one uvicorn worker on purpose: the write, export and sign-in
limits are kept in process memory (section 5).

## 2. Choosing a host

The stack needs, from any provider:

- **One Linux machine** (a VM or a dedicated server) with Docker Engine 24
  or newer and the Compose plugin. 1 vCPU, 1 GB RAM and 10 GB of disk are
  enough: the database is about 25 MB, the images about 10 MB, and the
  upload quota caps visitors' files at 200 MiB.
- **A public IPv4 address**, with TCP 80 and 443 and UDP 443 (HTTP/3)
  reachable. Nothing else needs to be open except your SSH port. The
  stack's Docker networks are IPv4 only, so serve the demo over IPv4 only
  unless you enable IPv6 for it (section 4).
- **A local disk** for the Docker volumes. The upload quota relies on
  `flock` on one host; FastStudio does not support a network filesystem
  shared by several hosts for it
  ([Upload quota](https://github.com/bekzod818/faststudio/blob/v1.1.1/docs/configuration.md#upload-quota)).

It does not fit, without changes, platforms that cannot run Docker Compose
with named volumes, that run several copies of the app (the limits are per
process), or that sleep idle containers (the reset loop must keep running).

Open decisions for the maintainer: the provider, the region, the domain
name, and who receives monitoring alerts.

## 3. DNS and TLS

1. Point an `A` record for the chosen name at the machine. **Do not
   publish an `AAAA` record** unless you have enabled IPv6 on the `edge`
   network as described in section 4: without it, IPv6 visitors either
   cannot connect or all reach Caddy from one address and share one
   sign-in, write and export budget, so one visitor can lock out every
   IPv6 visitor.
2. Put the name in `.env` next to `compose.yaml` (it is not a secret):

   ```bash
   echo "SILKROAD_DOMAIN=demo.example.org" > .env
   ```

3. Caddy gets and renews the certificate itself (Let's Encrypt or ZeroSSL)
   once the name resolves to the machine and ports 80 and 443 are
   reachable. It sends HSTS (`max-age` two years), so serve the name only
   over HTTPS from then on.

Locally, `SILKROAD_DOMAIN` defaults to `localhost` and Caddy uses its own
certificate authority: the browser warns once (`docker compose exec caddy
caddy trust` removes the warning).

## 4. Proxy and trusted client addresses

FastStudio's sign-in limits and the demo's write and export limits count
per client address, taken from `request.client.host`. Behind a proxy that
address is only right if the app trusts the proxy's `X-Forwarded-For`
header, and only from the proxy
([Write and export limits](https://github.com/bekzod818/faststudio/blob/v1.1.1/docs/configuration.md#write-and-export-limits)):

- Caddy sets `X-Forwarded-For` itself and does not pass on one a client
  sends.
- The app is not published to the host. uvicorn runs with
  `--proxy-headers` and trusts the header only from Caddy's fixed address
  on the `edge` network (`FORWARDED_ALLOW_IPS`, set from
  `SILKROAD_CADDY_IP`); `edge` holds only Caddy and the app.
- Change `SILKROAD_EDGE_SUBNET` and `SILKROAD_CADDY_IP` together, and only
  if the subnet collides with one of yours.

**Check it after the first start, from outside the machine.** From a
network other than the server's (your own connection, or a phone's), sign
in with a wrong password. Without an `AAAA` record the browser connects
over IPv4. Then run on the server:

```bash
docker compose exec postgres psql -U postgres -d silkroad -Atc \
  "SELECT client FROM faststudio_audit_event ORDER BY id DESC LIMIT 1"
```

It must print the public address you came from. If it prints an address
inside a Docker network (for example `172.x.0.1`, the gateway of a bridge
network), Docker's userland proxy forwarded the connection and hid the
client, so every visitor shares one budget. Turn it off in
`/etc/docker/daemon.json`, then restart Docker and the stack:

```json
{ "userland-proxy": false }
```

The audit log's admin page hides addresses on purpose, so use `psql`.

**IPv6 (optional, not tested here).** `compose.yaml` gives its networks no
IPv6, and its default stays that way. To serve IPv6 visitors with their
real addresses you would need all of the following, then the same check
over IPv6 (`curl -6`) from an outside network before publishing an `AAAA`
record:

- `"userland-proxy": false` and `"ip6tables": true` in
  `/etc/docker/daemon.json` (Docker 27 and newer have `ip6tables` on
  already);
- `enable_ipv6: true` and an IPv6 subnet (a private `fd00::/8` range) on
  the `edge` network, and a fixed IPv6 address for Caddy on it;
- Caddy's IPv6 address added to `FORWARDED_ALLOW_IPS` for the `app`
  service, because Caddy may then reach the app over IPv6.

Until that is done and checked, publish no `AAAA` record.

**Another proxy in front of Caddy** (a provider's load balancer or a CDN)
makes every visitor look like that proxy. Either keep it at layer 4 (TCP
passthrough, so Caddy still sees the client), or tell Caddy to trust it:
add `trusted_proxies static <the provider's published ranges>` to the
`servers` block in `docker/Caddyfile`, and check the address again as
above. Never trust `0.0.0.0/0`: anyone could then choose their own address
and their own budget.

## 5. The public-deployment controls (FastStudio 1.1, ADR-0031)

FastStudio 1.1 added four controls for admins reachable by people you do
not fully trust; all are off by default, and the demo turns each on in
`src/silkroad/app.py`. What each one guarantees, and its limits, is in
FastStudio's
[threat model, T15](https://github.com/bekzod818/faststudio/blob/v1.1.1/docs/threat-model.md#t15-public-deployments-adr-0031)
and
[ADR-0031](https://github.com/bekzod818/faststudio/blob/v1.1.1/docs/adr/0031-public-deployment-controls.md).

| Control | In the demo | Setting | FastStudio docs |
|---|---|---|---|
| Sign-in notice | `Admin(login_notice=...)`: the three demo accounts and their passwords, the reset period and "everything is fictional", in English, Uzbek and Russian (`silkroad/notice.py`). `/` redirects to the sign-in page | `SILKROAD_RESET_INTERVAL_MINUTES` (shown in the text) | [configuration.md](https://github.com/bekzod818/faststudio/blob/v1.1.1/docs/configuration.md) (`login_notice` row) |
| Protected accounts | `DatabaseAuthBackend(protected_usernames=("admin", "seller", "viewer"))`: their row, groups, password and sessions cannot be changed (`409 protected_account`) | none | [auth.md, Protected accounts](https://github.com/bekzod818/faststudio/blob/v1.1.1/docs/auth.md#protected-accounts) |
| Write and export limits | `InMemoryRateLimiter`s: 60 writes and 10 exports per client per 10 minutes; `429 rate_limited` with `Retry-After` | `SILKROAD_WRITE_LIMIT`, `SILKROAD_EXPORT_LIMIT`, `SILKROAD_WRITE_WINDOW_SECONDS` | [configuration.md, Write and export limits](https://github.com/bekzod818/faststudio/blob/v1.1.1/docs/configuration.md#write-and-export-limits) |
| Upload quota | `LocalStorage(quota_bytes=...)`: 200 MiB for all uploads; `507 storage_full` when full | `SILKROAD_UPLOAD_QUOTA_BYTES` | [configuration.md, Upload quota](https://github.com/bekzod818/faststudio/blob/v1.1.1/docs/configuration.md#upload-quota) |

What the demo adds around them:

- **Protected accounts do not cover group permissions** (FastStudio leaves
  editing a group's permissions allowed). The demo registers the users,
  groups and permissions admins read-only for everyone, so nobody can grant
  the shared accounts more.
- **The quota needs a body timeout at the proxy**, so a stalled upload does
  not hold its reserved bytes: Caddy cuts a request body after 30 seconds
  and limits it to 2 MB (`docker/Caddyfile`;
  [Deploying with uploads](https://github.com/bekzod818/faststudio/blob/v1.1.1/docs/configuration.md#deploying-with-uploads)).
- **The reset removes uploads behind FastStudio's back**, so it then drops
  the quota's count file under its lock, and FastStudio recounts the
  restored files on the next upload ([reset.md](reset.md)).
- **One worker.** The limiters count in process memory. To run several
  workers or machines, switch to `RedisRateLimiter` with its own `prefix`
  per limiter
  ([Redis and Valkey](https://github.com/bekzod818/faststudio/blob/v1.1.1/docs/configuration.md#redis-and-valkey))
  and to a shared `Storage`; the demo does neither.
- **Shared addresses share budgets.** Visitors behind one NAT (an office, a
  school, conference Wi-Fi) share 30 sign-ins per 15 minutes, 60 writes and
  10 exports per 10 minutes. Raise the limits before an event if needed.

The rest of the safety model (row scope, read-only fields, export cap,
audit redaction, idle timeout) is in [safety.md](safety.md).

## 6. Secrets

- **None are in the repository, and none go in `.env`.** On its first
  start the `keys` service generates a random `FASTSTUDIO_SECRET_KEY` (48
  bytes, URL-safe) and random database passwords into the `keys` and
  `db_keys` volumes. The app mounts only `keys`; the PostgreSQL superuser
  and reset-role passwords are in `db_keys`, which only PostgreSQL and the
  init and reset jobs mount.
- `.env` holds only the non-secret settings below, and Git ignores it.
- FastStudio refuses to start with a missing or weak secret key
  ([Generating a secret key](https://github.com/bekzod818/faststudio/blob/v1.1.1/docs/configuration.md#generating-a-secret-key)).
- **To rotate every secret**, remove the key and database volumes by
  name, then start again:

  ```bash
  docker compose down
  docker volume rm faststudio-demo_keys faststudio-demo_db_keys faststudio-demo_pgdata
  docker compose up -d --wait
  ```

  (The prefix is the Compose project name, by default the directory's
  name; `docker volume ls` shows it.) This signs everyone out, which every
  reset does anyway. Never remove `keys` or `db_keys` without `pgdata`:
  the generated passwords would no longer match the roles stored there.
  **Do not use `docker compose down -v`** for this: it also deletes
  `caddy_data`, so Caddy requests new certificates, and repeated requests
  run into the certificate authority's rate limits (Let's Encrypt allows
  only a few duplicate certificates per week).
- If you run the app outside Compose, put `FASTSTUDIO_SECRET_KEY` and
  `SILKROAD_DATABASE_URL` in the provider's secret store, never in a file in
  the repository (`.env.example` lists them).

## 7. Run it

```bash
git clone https://github.com/bekzod818/faststudio-demo.git
cd faststudio-demo
git checkout <the release tag or commit to deploy>
echo "SILKROAD_DOMAIN=demo.example.org" > .env
docker compose up -d --build --wait
```

The first start takes about a minute: it builds the image, generates the
secrets and seeds the template. Then open `https://demo.example.org/`; it
redirects to the sign-in page.

### Settings

All are optional except `SILKROAD_DOMAIN` on a server.

| Variable | Default | Meaning |
|---|---|---|
| `SILKROAD_DOMAIN` | `localhost` | Site address for Caddy and its certificate |
| `SILKROAD_HTTP_PORT` / `SILKROAD_HTTPS_PORT` | `80` / `443` | Host ports, for example `8080`/`8443` for a local run |
| `SILKROAD_RESET_INTERVAL_MINUTES` | `30` | Reset period; the sign-in notice states it |
| `SILKROAD_WRITE_LIMIT` / `SILKROAD_WRITE_WINDOW_SECONDS` | `60` / `600` | Writes per client per window |
| `SILKROAD_EXPORT_LIMIT` | `10` | Exports per client per window |
| `SILKROAD_UPLOAD_QUOTA_BYTES` | `209715200` | Total size of uploaded files (200 MiB) |
| `SILKROAD_EDGE_SUBNET` | `172.30.89.0/28` | Private subnet between Caddy and the app |
| `SILKROAD_CADDY_IP` | `172.30.89.10` | Caddy's address in that subnet, the only one the app trusts for `X-Forwarded-For` |

## 8. Data, the reset and backups

- **The data is generated.** The seed is deterministic, and the `reset`
  service restores the database and the uploads every 30 minutes, on the
  hour and at half past (UTC). How it works: [reset.md](reset.md).
- **Backups:** none are needed for the data. The only state worth keeping
  is the two key volumes, and losing them only means new secrets (section
  6). If you do keep backups, keep the volumes together: `pgdata`, `keys`
  and `db_keys` belong to each other.
- **Reset now:**

  ```bash
  docker compose exec reset silkroad-entrypoint python -m silkroad.reset reset
  ```

- **Rebuild the template** (after changing the seed by hand):

  ```bash
  docker compose run --rm init python -m silkroad.reset init
  ```

## 9. Updates

- FastStudio is pinned exactly (`faststudio[excel]==1.1.1` in
  `pyproject.toml`, with hashes in `uv.lock`); base images are pinned by
  digest and GitHub Actions by commit. Dependabot proposes updates weekly
  and each one runs the full CI, the browser tests included.
- **Upgrading FastStudio:** read its
  [upgrade notes](https://github.com/bekzod818/faststudio/blob/v1.1.1/docs/upgrading.md)
  and CHANGELOG, bump the pin, run `uv lock`, and run the gate (`uv run
  pytest`, ruff, mypy and the browser tests against a local stack, see the
  README). Watch FastStudio's
  [security policy](https://github.com/bekzod818/faststudio/blob/v1.1.1/SECURITY.md)
  and advisories: a security release should reach the demo the same day.
- **Deploying an update:**

  ```bash
  git fetch && git checkout <new tag or commit>
  docker compose up -d --build --wait
  ```

  If the update brings a migration or a new seed version, `init` rebuilds
  the template on its own. Everyone is signed out at the next reset at the
  latest.
- **Rolling back:** check out the previous tag or commit and run the same
  command. The data needs no rollback: `init` rebuilds the template for
  the checked-out version.

## 10. Monitoring

```bash
docker compose ps                     # every long-running service healthy
docker compose logs -f app reset      # requests, errors, and the resets
```

Set up, outside the machine:

- **An uptime check** on `https://<domain>/healthz` (the app through Caddy)
  and on `https://<domain>/admin/` (the SPA), every few minutes.
- **The reset:** the `reset` service logs `reset done in ...` every 30
  minutes. Alert if it is missing for more than an hour.
- **Errors:** count `500` responses in the app log. A few `429` (limits)
  and `507` (upload quota full) are expected from a public demo; many in a
  row from one address mean abuse or a NAT that needs higher limits.
- **Disk:** free space on the volume that holds Docker's data (uploads are
  capped by the quota; the database and logs are not). Configure Docker's
  log rotation (`log-opts` `max-size` in `daemon.json`) if the provider's
  image does not.
- **The certificate:** Caddy renews it on its own; an expiry check in the
  uptime monitor catches a failed renewal (for example after a DNS change).

## 11. Optional: a SELECT-only viewer instance

For extra assurance you can run a second, read-only copy of the demo, for
example at `view.demo.example.org`. It connects as a role that cannot change
the domain data at all, even through a bug in the demo or in FastStudio.

FastStudio still writes a few rows when someone signs in, so this role needs:

- `SELECT` on every table;
- `INSERT`, `UPDATE` and `DELETE` on `faststudio_session` (sign-in and sign-out);
- `UPDATE (last_login)` on `faststudio_user`;
- `INSERT` on `faststudio_audit_event` (sign-ins, failed sign-ins and
  sign-outs are recorded, so the table fills even without changes);
- `USAGE` on the sequences of those tables.

Sketch, run as `silkroad_reset` against the template before locking it (that
is, as an extra step in `reset.init`), so that every reset copies the grants:

```sql
CREATE ROLE silkroad_readonly LOGIN PASSWORD '...';   -- from a generated key file
GRANT USAGE ON SCHEMA public TO silkroad_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO silkroad_readonly;
GRANT INSERT, UPDATE, DELETE ON faststudio_session TO silkroad_readonly;
GRANT UPDATE (last_login) ON faststudio_user TO silkroad_readonly;
GRANT INSERT ON faststudio_audit_event TO silkroad_readonly;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO silkroad_readonly;
```

Database-level grants such as `CONNECT` are not copied from a template to
the databases made from it. The live database therefore relies on
PostgreSQL's default `CONNECT` for `PUBLIC` (the `silkroad_app` role does
too); the stack revokes it only on the `postgres` database. If you revoke
it on the live database as well, grant `CONNECT` on it to each role after
every swap (an extra step at the end of `reset.reset`).

The instance is a second `app` service with `SILKROAD_DATABASE_URL` pointing at
this role, behind a second Caddy site. Writes then fail in the database with a
permission error (FastStudio answers 500), so pair it with a viewer-only login.

This instance is **not** part of the default stack and is not covered by the
tests. Check the table names against your FastStudio version
(`\dt faststudio_*` in `psql`) before you use the grants above.

## 12. Pre-launch checklist

Before the maintainer makes the demo public:

- [ ] Provider, region and domain chosen by the maintainer; the DNS `A`
      record points at the machine; no `AAAA` record unless the IPv6 steps
      of section 4 are done and checked.
- [ ] Firewall: only SSH, TCP 80 and 443, and UDP 443 are open; PostgreSQL
      and the app are not published (`docker compose ps` shows ports only
      on `caddy`).
- [ ] The deployed commit passed CI (lint, tests, browser tests) and pins
      the intended FastStudio release (`docker compose exec app python -c
      "import faststudio; print(faststudio.__version__)"`).
- [ ] `.env` holds only `SILKROAD_DOMAIN` and non-secret settings; no
      secret is in the repository or the shell history.
- [ ] `https://<domain>/` redirects to the sign-in page, which shows the
      notice in English, Uzbek and Russian; the certificate is valid and
      HSTS is sent.
- [ ] Each demo account signs in; "Change password" and "Sign out
      everywhere" are not offered; Users shows three "Protected account"
      badges.
- [ ] The audit log stores your real public address (section 4), checked
      from an outside network over IPv4 and, if an `AAAA` record is
      published, over IPv6; never an address inside a Docker network.
- [ ] Limits answer as expected: wrong passwords for one account give
      `429` within six attempts;
      an upload over 1 MB gives `413`.
- [ ] A manual reset works and the next scheduled one appears in the
      `reset` log.
- [ ] Uptime, reset and disk monitoring are in place, with alerts going to
      a person.
- [ ] The README's "Live demo" line is updated with the address.
