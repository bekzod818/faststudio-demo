# Silk Road Market: FastStudio live demo

The live demo of [FastStudio](https://github.com/bekzod818/faststudio), a
modern admin studio for FastAPI and SQLAlchemy 2.0. It is a fictional
marketplace for Uzbek handicrafts that uses the FastStudio 1.1 features through
the public, documented API only. FastStudio is not patched or forked.

![Dashboard](docs/screenshots/dashboard-light.png)

**Live demo:** _the address will be added once the demo is deployed._

## Demo accounts

| Account | Password | What it shows |
|---|---|---|
| `admin` | `silkroad-admin` | Broad rights over all marketplace data and the audit log; cannot change users, groups or permissions |
| `seller` | `silkroad-seller` | Row-level visibility: only its own three shops and their products, orders and reviews |
| `viewer` | `silkroad-viewer` | View and export only |

The sign-in page lists these accounts. All data resets every 30 minutes. The
demo accounts cannot be changed. Every shop, customer and order is fictional.
See [docs/safety.md](docs/safety.md) for how the demo stays safe with public
credentials.

## Run it yourself

You need Docker with the Compose plugin:

```bash
git clone https://github.com/bekzod818/faststudio-demo.git
cd faststudio-demo
docker compose up --build --wait
```

Open https://localhost/ (it redirects to the sign-in page). Caddy's local
certificate makes the browser warn once. If ports 80 and 443 are taken, run
`SILKROAD_HTTP_PORT=8080 SILKROAD_HTTPS_PORT=8443 docker compose up --build --wait`
and open https://localhost:8443/.

No configuration and no secrets are needed: the stack generates its own random
keys. To deploy on a server with your own domain, see
[docs/deployment.md](docs/deployment.md).

## Feature map

Where each FastStudio 1.1 feature appears in the demo.

### Models, lists and forms

| Feature | Where |
|---|---|
| Declarative `ModelAdmin`: `list_display`, `search_fields`, `ordering` | Every model, for example **Products**: search by name or SKU, sort by any column |
| `list_filter` on enum, boolean and adapter choices | Products → status; Sellers → verified; Promotions → active; Reviews → rating (★ to ★★★★★) |
| Relation and range filters (1.1) | Products → seller, category, stock, created; Orders → customer, total, created; Reviews → product, created; Sellers → region; Promotions → valid from; Customers → city, created |
| Enum choice labels (`choice_labels`, 1.1) | Product and order statuses in English, Uzbek and Russian |
| `readonly_fields` | Products → status (changed only by actions), units sold, published; Sellers → verified; Orders → number, total |
| `exclude` | Sellers → the owning account; Audit log → visitor IP and typed username |
| `can_create` / `can_edit` / `can_delete` | Users, Groups and Permissions are view-only |
| `column_labels`, `help_texts`, `name`, `name_plural`, `icon` | Every model, in three languages |
| Widgets: `textarea`, `email`, `tel`, `color`, `code` | Products → description, main color, attributes; Customers → e-mail, phone |
| Field types: string, text, integer, decimal, boolean, enum, date, date and time, `TIME`, JSON, image | Products, Orders (delivery window), Promotions (validity dates), Sellers |
| Foreign keys | Product → seller and category; Order → customer and address |
| Self-referencing foreign key (a tree) | Categories → parent category, with a children panel |
| Many-to-many (`many_to_many`) | Products ↔ tags; Promotions ↔ products |
| Composite primary key | **Order items** (`order_id`, `product_id`) |
| Related panels (`related`) | Order → its items; Customer → addresses and orders; Region → cities; Seller → products |
| Field adapters (`FieldAdapter`) | `UZS` (whole som), `RATING` (stars, filterable), `COLOR` (`#rrggbb`), `ATTRIBUTES` (flat JSON) in `types.py` |

### Permissions and visibility

| Feature | Where |
|---|---|
| `contrib.auth` users, groups and permissions | Groups Admin, Seller, Operator and Viewer; three demo users, none of them a superuser |
| `extra_permissions` | `products.publish`, `products.discount`, `orders.ship`, `sellers.verify`, `sellers.see_all` |
| Permission hooks (`has_*_permission`) | The account models refuse every write |
| Row-level visibility (`visible_rows`) | `seller` sees only its own shops in lists, choices, records, dashboard and exports (`scope.py`) |
| Protected accounts (`protected_usernames`, 1.1) | `admin`, `seller` and `viewer`: nobody can change their row, groups, password or sessions; marked "Protected account" |

### Actions, dashboard, export, audit

| Feature | Where |
|---|---|
| Row and bulk actions, with refusals (`ActionRefused`) | Products → Publish (needs stock), Unpublish, Discount 10 % / 20 % (keeps a minimum price); Orders → Mark as shipped (paid orders only); Sellers → Verify, Remove verification |
| `delete_selected` (opt-in) | Tags, Promotions, Reviews |
| Dashboard: `Metric`, `Chart` (line, bar), `RecentRecords` | Home page: 4 metrics, revenue per month, orders by status, new customers per month, top products, latest orders |
| CSV and Excel export (`faststudio[excel]`), `max_export_rows` | Products, Orders, Customers, Reviews |
| Audit log (`contrib.audit`) with `audit_redact` | **Audit log**; customer phone and e-mail are masked, visitor addresses are hidden |

### Files, languages, branding, sessions

| Feature | Where |
|---|---|
| Image uploads with `LocalStorage` | Seller logo, product image, product gallery; 1 MB per file |
| Upload quota (`quota_bytes`, 1.1) | 200 MiB for all uploads; a full quota answers `507` |
| English, Uzbek and Russian, with a switcher; host labels per language | Every page; action messages use `request_locale` |
| `Theme`: primary colors, light and dark logo, favicon | Teal theme and dome logo (`branding/`) |
| Light and dark mode | Theme button in the header |
| Server-side sessions (`contrib.sessions`), idle timeout | Signed out after 15 minutes without activity; the reset ends every session |
| Security defaults | CSRF, strict CSP, rate-limited sign-in, secure cookies, argon2 |
| Sign-in notice (`login_notice`, 1.1) | The demo accounts and the reset period above the sign-in form, in three languages |
| Write and export limits (`write_rate_limiter`, `export_rate_limiter`, 1.1) | 60 writes and 10 exports per visitor address per 10 minutes, then `429` |

### Not shown, and why

- **Synchronous SQLAlchemy sessions** and **SQLModel**: the demo uses async
  SQLAlchemy with asyncpg.
- **Redis or Valkey** for sessions and rate limits (`faststudio[redis]`): one
  process needs neither.
- **MySQL, SQLite and the other databases**: the demo runs on PostgreSQL.
- **Custom fonts** (`Theme(font_files=...)`): the theme uses the system font.
- **Password change and "sign out everywhere"**: refused for the shared
  accounts (protected accounts), so the admin does not offer them.

## Screenshots

| | |
|---|---|
| ![Sign-in page with the demo accounts](docs/screenshots/sign-in.png) | ![Dashboard, dark](docs/screenshots/dashboard-dark.png) |
| ![Products](docs/screenshots/products.png) | ![Order with its items](docs/screenshots/order-items.png) |
| ![Product form](docs/screenshots/product-form.png) | ![Product form in Uzbek](docs/screenshots/product-form-uz.png) |

To refresh them from a running stack, run `uv run python scripts/screenshots.py`.

## Documentation

- [docs/safety.md](docs/safety.md): the safety model, and the FastStudio issues
  found while building the demo
- [docs/reset.md](docs/reset.md): how the 30-minute reset works
- [docs/deployment.md](docs/deployment.md): deploying on any provider (not
  deployed yet), operations, monitoring, a pre-launch checklist, and an
  optional SELECT-only instance

## Development

```bash
uv sync
docker compose -f compose.test.yaml up -d --wait     # PostgreSQL for the tests
uv run pytest                                        # unit and integration tests
uv run ruff check . && uv run ruff format --check . && uv run mypy

# Browser smoke tests against a running stack:
uv run playwright install chromium
SILKROAD_HTTP_PORT=8080 SILKROAD_HTTPS_PORT=8443 docker compose up --build --wait
SILKROAD_E2E_URL=https://localhost:8443 uv run pytest -m e2e
```

Layout:

- `src/silkroad/`
  - `models.py`, `types.py`: domain and adapters
  - `admin/`: `ModelAdmin` classes
  - `access.py`, `scope.py`: groups and row scope
  - `actions.py`, `dashboard.py`: actions and dashboard widgets
  - `notice.py`, `storage.py`, `headers.py`: sign-in notice, upload rules,
    host headers
  - `seed/`, `reset.py`: data
- `migrations/`: Alembic migrations
- `docker/`, `compose.yaml`, `Dockerfile`: the stack
- `tests/`: pytest; `tests/e2e/` holds the Playwright tests

## License

MIT, see [LICENSE](LICENSE). FastStudio is MIT-licensed as well.
