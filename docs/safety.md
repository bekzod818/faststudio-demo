# Safety model

The demo is open to anonymous visitors with published credentials. Anyone can
sign in, and some will try to break things. This page lists what protects the
demo, where each protection lives, and the test that pins it.

Everything here uses FastStudio 1.0's public API or plain FastAPI and
PostgreSQL. Nothing in FastStudio is patched. Where FastStudio has no hook for
something, the gap is listed at the end as a proposed FastStudio issue.

## Accounts

| Protection | How | Test |
|---|---|---|
| Three shared accounts, none a superuser | `access.bootstrap_access`; groups Admin, Seller, Viewer (and Operator, unused by a demo account) | `test_access.py` |
| Demo accounts cannot be changed | No password change, no sign-out-everywhere, no account management: `DemoAuthBackend` turns these capabilities off, so the endpoints answer 404 | `test_accounts_readonly.py` |
| Users, groups and permissions are view-only for everyone | `_ReadOnly` admins: `can_create`, `can_edit` and `can_delete` are false, and the permission hooks return false as well | `test_accounts_readonly.py` |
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
| Total upload quota (200 MiB by default) | `QuotaStorage` reserves room for each upload under a short lock, streams outside it, and answers 503 once full; a slow upload blocks no one; the reset restores the seed files | `test_uploads.py` |
| Request bodies are at most 2 MB, and must arrive within 30 s | Caddy `request_body max_size 2MB`, `timeouts read_body 30s` | manual |
| Uploaded files are served only through the admin | FastStudio serves them with permissions, row scope and a sandbox CSP | FastStudio's own tests |

## Request rates

| Protection | How | Test |
|---|---|---|
| Sign-in attempts | FastStudio's default: 5 per 15 minutes per client and username, and 30 per 15 minutes per client IP (successful sign-ins count too) | FastStudio's own tests |
| Writes | `WriteRateLimit` middleware: 60 POST/PUT/PATCH/DELETE requests per 10 minutes per client IP under `/admin/api/`, then 429 with `Retry-After` | `test_ratelimit.py` |
| Exports | `WriteRateLimit`: 10 exports per 10 minutes per client IP (each builds up to 25,000 rows) | `test_ratelimit.py` |
| One upload, one export at a time per account per process | FastStudio's default | FastStudio's own tests |

The client IP comes from Caddy's `X-Forwarded-For`. Caddy sets that header
itself and ignores one sent by the client. The app is not published to the
host, and uvicorn trusts the header only from Caddy's fixed address on the
`edge` network, which holds just Caddy and the app (`FORWARDED_ALLOW_IPS`). The demo's own limits count
IPv6 clients per /64, because one host usually controls a whole /64;
FastStudio's sign-in limit counts each address.

Docker can hide real client addresses: with its default userland proxy, IPv6
clients (and some setups' IPv4 clients) all arrive with the bridge gateway's
address and would share one budget. [deploy.md](deploy.md#client-addresses)
shows how to check and fix this.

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
- FastStudio's strict CSP on the admin. The landing page has its own CSP
  without `script-src` (it has no scripts) and the same `nosniff`, frame and
  referrer headers (`HostSecurityHeaders`).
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

## Gaps in FastStudio 1.0

Filed as FastStudio issues while building the demo.

Bugs:

- [#144](https://github.com/bekzod818/faststudio/issues/144): PostgreSQL with
  asyncpg returns `NUMERIC(p, 0)` values that end in zero groups as
  `Decimal('1E+4')`, and FastStudio 1.0 sends them as `"1E+4"`. The demo
  avoids this: the `UZS` adapter formats prices and line amounts, and order
  totals are `BIGINT`.
- [#134](https://github.com/bekzod818/faststudio/issues/134): disabled select
  fields look editable (Products → Status).

Proposals:

- [#135](https://github.com/bekzod818/faststudio/issues/135): a notice on the
  sign-in page. The demo uses its own landing page for now.
- [#136](https://github.com/bekzod818/faststudio/issues/136): protect specific
  accounts from changes.
- [#137](https://github.com/bekzod818/faststudio/issues/137): a built-in
  per-client limit for writes and exports. The demo uses `WriteRateLimit`.
- [#138](https://github.com/bekzod818/faststudio/issues/138): a total upload
  quota. The demo uses `QuotaStorage`.
- [#139](https://github.com/bekzod818/faststudio/issues/139): actions with
  parameters. The demo has fixed 10 % and 20 % discounts.
- [#140](https://github.com/bekzod818/faststudio/issues/140): several files per
  upload field. The demo has a separate `ProductImage` model.
- [#141](https://github.com/bekzod818/faststudio/issues/141): foreign key,
  date range and number range filters.
- [#142](https://github.com/bekzod818/faststudio/issues/142): dashboard widgets
  over adapted fields and related models. The demo keeps a `units_sold` column.
- [#143](https://github.com/bekzod818/faststudio/issues/143): localized labels
  for enum values.
