# Safety model

The demo is open to anonymous visitors with published credentials. Anyone can
sign in, and some will try to break things. This page lists what protects the
demo, where each protection lives, and the test that pins it.

Everything here uses FastStudio 1.1's public API or plain FastAPI and
PostgreSQL. Nothing in FastStudio is patched. FastStudio 1.1 added the
controls for public deployments that the demo used to build itself
(ADR-0031); the issues the demo filed are listed at the end with their
state.

## Accounts

| Protection | How | Test |
|---|---|---|
| Three shared accounts, none a superuser | `access.bootstrap_access`; groups Admin, Seller, Viewer (and Operator, unused by a demo account) | `test_access.py` |
| Demo accounts cannot be changed | FastStudio's protected accounts: `DatabaseAuthBackend(protected_usernames=...)` names all three, so their row, groups, password and sessions cannot be changed (`409 protected_account`); the admin hides "Change password" and "Sign out everywhere" and marks them "Protected account" | `test_accounts_readonly.py` |
| Users, groups and permissions are view-only for everyone | `_ReadOnly` admins: `can_create`, `can_edit` and `can_delete` are false, and the permission hooks return false as well. This also covers what protected accounts leave open: editing a group's permissions | `test_accounts_readonly.py` |
| Nobody can see or reassign which account owns a shop | `SellerAdmin.exclude = ("owner_id",)` | `test_scope.py` |
| Only the marketplace verifies shops | `verified` is read-only; the Verify actions need `sellers.verify`, which the Seller group lacks | `test_actions.py` |
| The audit log shows no visitor IP addresses or typed usernames | `AuditAdmin` excludes `client` and `submitted_username` (a failed sign-in may hold a real e-mail address) | `test_dashboard_export_audit.py` |
| The seller account sees only its own three shops | `visible_rows` hooks in `scope.py`: lists, choices, records and writes | `test_scope.py` |

The `admin` account holds every permission, but the account models stay
read-only because of the hooks above. It cannot lock other visitors out.

## Data

| Protection | How | Test |
|---|---|---|
| Everything resets every 30 minutes | Template database plus an atomic rename swap ([reset.md](reset.md)) | `test_reset.py` |
| Only fictional data | Deterministic seed from curated lists of fictional names; e-mail addresses use the reserved `example.com` (customers) and `.test` (demo accounts) domains | `test_seed.py` |
| Bounded text | Every string column has a length limit, and FastStudio validates lengths before writing | `test_admin_models.py` |
| Bounded JSON | The `Attributes` adapter allows at most 20 flat keys, finite numbers and 2 KB | `test_admin_models.py` |
| Product status changes only through the Publish and Unpublish actions | `status` is read-only; the actions check stock | `test_actions.py` |
| Stock and quantities stay valid | `CHECK` constraints in the database (409) | `test_admin_models.py` |
| Personal fields are masked in the audit log | `CustomerAdmin.audit_redact = ("phone", "email")` | `test_dashboard_export_audit.py` |
| Exports are capped | `Admin(max_export_rows=25_000)` | `test_dashboard_export_audit.py` |

## Uploads

| Protection | How | Test |
|---|---|---|
| Images only, at most 1 MB each | `Upload(kind="image", max_bytes=1_000_000)`; FastStudio checks file signatures | `test_uploads.py` |
| Total upload quota (200 MiB by default) | FastStudio's `LocalStorage(quota_bytes=...)`: each 64 KiB piece is reserved before it is written, so the quota is never passed; a full quota answers `507 storage_full` and keeps nothing; a slow upload blocks no one | `test_uploads.py` |
| The quota stays exact across resets | The reset restores the seed files, keeps FastStudio's quota lock and deletes its count under that lock, so FastStudio recounts the files on disk ([reset.md](reset.md)) | `test_reset.py` |
| Request bodies are at most 2 MB, and must arrive within 30 s | Caddy `request_body max_size 2MB`, `timeouts read_body 30s` | manual |
| Uploaded files are served only through the admin | FastStudio serves them with permissions, row scope and a sandbox CSP | FastStudio's own tests |

## Request rates

| Protection | How | Test |
|---|---|---|
| Sign-in attempts | FastStudio's default: 5 per 15 minutes per client and username, and 30 per 15 minutes per client IP (successful sign-ins count too) | FastStudio's own tests |
| Writes | FastStudio's `write_rate_limiter`: 60 writes (create, update, delete, actions, uploads) per 10 minutes per client, then `429 rate_limited` with `Retry-After`; counted after the session and CSRF checks | `test_ratelimit.py` |
| Exports | FastStudio's `export_rate_limiter`: 10 exports per 10 minutes per client (each builds up to 25,000 rows) | `test_ratelimit.py` |
| One upload, one export at a time per account per process | FastStudio's default | FastStudio's own tests |

The client IP comes from Caddy's `X-Forwarded-For`. Caddy sets that header
itself and ignores one sent by the client. The app is not published to the
host, and uvicorn trusts the header only from Caddy's fixed address on the
`edge` network, which holds just Caddy and the app (`FORWARDED_ALLOW_IPS`).
The write and export limits count IPv6 clients per /64, because one host
usually controls a whole /64; FastStudio's sign-in limit counts each
address.

Docker can hide real client addresses: with its default userland proxy,
clients can all arrive with a Docker network's gateway address and share one
budget. The stack's networks are IPv4 only, so IPv6 visitors always would:
the demo is served over IPv4 only (no `AAAA` record) unless IPv6 is enabled
on the `edge` network.
[deployment.md](deployment.md#4-proxy-and-trusted-client-addresses) shows
how to check and fix this.

Known effects on shared accounts:

- Visitors behind one IP address (an office, a school, conference Wi-Fi) share
  30 sign-ins per 15 minutes, 60 writes and 10 exports per 10 minutes.
- Visitors signed in as `seller` at the same moment share the one-upload rule,
  so a second simultaneous upload gets a 429.

All limiters are in memory, so the app runs as a single uvicorn worker.

## Sessions and headers

- Server-side sessions (`contrib.sessions`), signed out after 15 minutes
  without activity. The reset clears all sessions.
- Secure, HTTP-only, SameSite cookies; CSRF on every write, sign-in included.
- FastStudio's strict CSP on the admin. The host's own responses (the
  redirect from `/` to the admin, `/healthz`, its 404s) get
  `default-src 'none'` and the same `nosniff`, frame and referrer headers
  (`HostSecurityHeaders`).
- The sign-in notice is public text by design: it holds only the demo
  credentials and the reset notice.
- HTTPS and HSTS from Caddy.

## Secrets

- No secret is in the repository. `docker compose up` generates a random
  `FASTSTUDIO_SECRET_KEY` and random database passwords once (`silkroad.keys`)
  into two volumes. The app mounts only `keys` (its secret key and its own
  database password). The superuser and reset passwords are in `db_keys`,
  which only PostgreSQL and the init and reset jobs mount; none of these is
  reachable from outside.
- The app connects as `silkroad_app`. That role can read and write rows, but it
  cannot create databases or roles, and it is not the owner of the tables.
- Only the reset job connects as `silkroad_reset` (`CREATEDB`, plus
  `pg_signal_backend` to end sessions during the swap).
- PostgreSQL is not published to the host and is not on the `edge` network.
- Base images are pinned by digest and GitHub Actions by commit; Dependabot
  proposes updates, and each one runs the full CI.

## FastStudio issues filed from the demo

Filed while building the demo on FastStudio 1.0, with their state on 1.1.1.

Fixed or added, and used by the demo:

- [#134](https://github.com/bekzod818/faststudio/issues/134) (fixed in 1.1):
  disabled select fields look editable (Products → Status).
- [#135](https://github.com/bekzod818/faststudio/issues/135) (1.1,
  `login_notice`): the demo's own landing page is gone; `/` redirects to the
  sign-in page, which shows the accounts. The notice is fixed text, so it
  states the reset period but no longer the time of the next reset.
- [#136](https://github.com/bekzod818/faststudio/issues/136) (1.1, protected
  accounts): replaces the `DemoAuthBackend` wrapper.
- [#137](https://github.com/bekzod818/faststudio/issues/137) (1.1,
  `write_rate_limiter`, `export_rate_limiter`): replaces the `WriteRateLimit`
  middleware.
- [#138](https://github.com/bekzod818/faststudio/issues/138) (1.1,
  `LocalStorage(quota_bytes=...)`): replaces the `QuotaStorage` wrapper. A
  full quota now answers `507` instead of `503`.
- [#141](https://github.com/bekzod818/faststudio/issues/141) (1.1): relation
  and range filters on products, orders, reviews, sellers, promotions and
  customers.
- [#143](https://github.com/bekzod818/faststudio/issues/143) (1.1,
  `choice_labels`): product and order statuses in three languages.
- [#144](https://github.com/bekzod818/faststudio/issues/144) (fixed in
  1.0.1): `NUMERIC(p, 0)` values such as `Decimal('1E+4')` were sent as
  `"1E+4"`. The demo keeps what it built around it, because each is still
  the right choice for the domain: the `UZS` adapter (whole som, range
  checks, and the `FieldAdapter` showcase) and `BIGINT` order totals (going
  back to `NUMERIC` would need a migration and changes nothing visible).

Still open (FastStudio v1.2):

- [#139](https://github.com/bekzod818/faststudio/issues/139): actions with
  parameters. The demo has fixed 10 % and 20 % discounts.
- [#140](https://github.com/bekzod818/faststudio/issues/140): several files per
  upload field. The demo has a separate `ProductImage` model.
- [#142](https://github.com/bekzod818/faststudio/issues/142): dashboard widgets
  over adapted fields and related models. The demo keeps a `units_sold` column.
