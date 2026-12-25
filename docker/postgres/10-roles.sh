#!/bin/sh
# Runs once, when the PostgreSQL volume is first initialized.
# silkroad_reset: builds and swaps the databases (CREATEDB, may end sessions).
# silkroad_app:   what the web app connects as (table rights only, no CREATEDB).
set -eu
KEYS=/run/silkroad/db-keys
APP_PASSWORD=$(cat "$KEYS/app_password")
RESET_PASSWORD=$(cat "$KEYS/reset_password")
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v app_password="$APP_PASSWORD" -v reset_password="$RESET_PASSWORD" <<'SQL'
CREATE ROLE silkroad_reset LOGIN CREATEDB PASSWORD :'reset_password';
GRANT pg_signal_backend TO silkroad_reset;
CREATE ROLE silkroad_app LOGIN NOCREATEDB NOCREATEROLE PASSWORD :'app_password';
REVOKE CONNECT ON DATABASE postgres FROM PUBLIC;
GRANT CONNECT ON DATABASE postgres TO silkroad_reset;
SQL
