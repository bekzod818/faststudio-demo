#!/bin/sh
# Fills settings from the generated secrets volume unless they are set already.
set -eu
KEYS=/run/silkroad/keys
read_key() { [ -f "$KEYS/$1" ] && cat "$KEYS/$1"; }

: "${FASTSTUDIO_SECRET_KEY:=$(read_key secret_key)}"
export FASTSTUDIO_SECRET_KEY

APP_PASSWORD="${SILKROAD_APP_PASSWORD:-$(read_key app_password)}"
RESET_PASSWORD="${SILKROAD_RESET_PASSWORD:-$(read_key reset_password)}"
DB_HOST="${SILKROAD_DB_HOST:-postgres}"
DB_NAME="${SILKROAD_DATABASE_NAME:-silkroad}"

: "${SILKROAD_DATABASE_URL:=postgresql+asyncpg://silkroad_app:${APP_PASSWORD}@${DB_HOST}:5432/${DB_NAME}}"
: "${SILKROAD_RESET_ADMIN_URL:=postgresql+asyncpg://silkroad_reset:${RESET_PASSWORD}@${DB_HOST}:5432/postgres}"
export SILKROAD_DATABASE_URL SILKROAD_RESET_ADMIN_URL

exec "$@"
