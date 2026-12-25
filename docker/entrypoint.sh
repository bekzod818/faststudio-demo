#!/bin/sh
# Fills settings from the generated key volumes unless they are set already.
# The web app mounts only /run/silkroad/keys (secret key, app password); the
# init and reset jobs also mount /run/silkroad/db-keys (reset role password).
set -eu
read_key() { [ -f "$1/$2" ] && cat "$1/$2" || true; }
APP_KEYS=/run/silkroad/keys
DB_KEYS=/run/silkroad/db-keys

: "${FASTSTUDIO_SECRET_KEY:=$(read_key "$APP_KEYS" secret_key)}"
export FASTSTUDIO_SECRET_KEY

DB_HOST="${SILKROAD_DB_HOST:-postgres}"
DB_NAME="${SILKROAD_DATABASE_NAME:-silkroad}"
APP_PASSWORD="${SILKROAD_APP_PASSWORD:-$(read_key "$APP_KEYS" app_password)}"
: "${SILKROAD_DATABASE_URL:=postgresql+asyncpg://silkroad_app:${APP_PASSWORD}@${DB_HOST}:5432/${DB_NAME}}"
export SILKROAD_DATABASE_URL

RESET_PASSWORD="${SILKROAD_RESET_PASSWORD:-$(read_key "$DB_KEYS" reset_password)}"
if [ -n "$RESET_PASSWORD" ]; then
  : "${SILKROAD_RESET_ADMIN_URL:=postgresql+asyncpg://silkroad_reset:${RESET_PASSWORD}@${DB_HOST}:5432/postgres}"
  export SILKROAD_RESET_ADMIN_URL
fi
unset APP_PASSWORD RESET_PASSWORD

exec "$@"
