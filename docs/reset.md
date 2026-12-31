# The 30-minute reset

Every 30 minutes (on the hour and at half past, UTC), the `reset` service puts
the database and the uploaded files back to the seeded state. A reset takes
under a second. Visitors see either the old data or the new data, never a mix.

## How it works

1. **Template, built once.** `python -m silkroad.reset init` creates the
   `silkroad_template` database, runs the Alembic migrations, seeds it
   (`silkroad.seed`) and writes the seed images into the `seed_uploads`
   volume. It then locks the template (`IS_TEMPLATE true`,
   `ALLOW_CONNECTIONS false`) and records a **build stamp** as the database
   comment: the Alembic head revision and `seed.SEED_VERSION`.
2. **Copy.** Each reset runs `CREATE DATABASE silkroad_next TEMPLATE
   silkroad_template`. This is a file-level copy, about 0.2 s for the full data
   set.
3. **Move dates forward.** The seed's dates are relative to a fixed anchor
   (`2026-12-01 12:00 UTC`). The reset adds `now − anchor` to every timestamp
   and date in the copy. "Last 30 days" and the dashboard's months therefore
   always look current.
4. **Swap.** In one short step (1–120 ms):
   - block new connections to `silkroad`;
   - end its sessions (`pg_terminate_backend`);
   - rename it to `silkroad_old`;
   - rename `silkroad_next` to `silkroad`;
   - drop `silkroad_old`.
5. **Files.** `sync_tree` makes the `uploads` volume hold exactly the seed
   files again: it deletes uploads and restores changed or deleted images.
   It leaves FastStudio's upload quota files (`.faststudio-usage` and
   `.faststudio-quota.lock` at the root) alone meanwhile, and at the end
   deletes the count while holding the quota's lock. FastStudio rebuilds a
   missing count from the files on disk on the next upload, so the quota
   counts exactly the restored files
   ([Upload quota](https://github.com/bekzod818/faststudio/blob/v1.1.1/docs/configuration.md#upload-quota)).
   An upload still running during the reset is not under-counted: the
   recount runs in the app process, which skips its own unfinished files
   and adds what it has reserved for them instead (FastStudio 1.1.1,
   `_Quota._rescan`; the demo runs one app process). If the reset removed
   such an upload's unfinished file, the upload fails and gives its
   reservation back. Leftover copies of the count from a crash
   (`.faststudio-usage.tmp-*`) are deleted under the same lock.

During the swap the app's connection pool may briefly hit a missing database.
`db.make_engine` retries the three error codes the swap can cause:

| SQLSTATE | Meaning |
|---|---|
| `3D000` | database does not exist |
| `55000` | database does not allow connections |
| `57P03` | cannot connect now |

It retries up to 40 × 0.1 s and pings pooled connections before use. A request
running exactly during the swap can fail once; the test suite pins this at one
error at most (`test_reset.py::test_readers_see_old_or_new_never_a_mix`).

Each reset ends every session, because sessions live in the database. Visitors
sign in again.

## Commands

```bash
# Inside the stack (the reset service runs the loop on its own):
docker compose exec reset silkroad-entrypoint python -m silkroad.reset reset   # reset now
docker compose run --rm init python -m silkroad.reset init                    # rebuild the template
```

`init --if-missing`, which the `init` service runs on every `docker compose
up`, keeps the template if it is complete and its build stamp matches the
code. Otherwise it rebuilds the template:

- after an interrupted first run (the template was never locked);
- after an upgrade that adds a migration;
- after a change to the generated data. Bump `SEED_VERSION` in
  `src/silkroad/seed/__init__.py` when you change it.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `SILKROAD_RESET_INTERVAL_MINUTES` | `30` | Reset period, aligned to the wall clock (UTC) |
| `SILKROAD_RESET_ADMIN_URL` | built by the entrypoint | Maintenance connection as `silkroad_reset` (to the `postgres` database) |
| `SILKROAD_DATABASE_NAME` | `silkroad` | Live database name |
| `SILKROAD_APP_ROLE` | `silkroad_app` | Role that gets `CONNECT` and table rights on the template |
| `SILKROAD_UPLOADS_DIR` | `/data/uploads` | Live uploads |
| `SILKROAD_SEED_UPLOADS_DIR` | `/data/seed-uploads` | Seed copy of the uploads |

The sign-in notice states the period (`SILKROAD_RESET_INTERVAL_MINUTES`),
which the app and the reset job both read.

## Notes

- The seed is deterministic (`random.Random(20261225)`). Two runs write
  identical rows and files (`test_seed.py`). The full seed takes about 10 s:
  2,000 products, 20,000 orders, 40,000 order lines, 8,000 reviews and
  5,000 customers.
- Because dates move continuously, seasonal peaks (for example the
  December spike) move with the calendar: they stay a fixed number of months
  before "now".
