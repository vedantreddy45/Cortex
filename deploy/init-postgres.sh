#!/bin/sh
# The bootstrap role installs pgvector once. The API owns only its own schema.
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\getenv app_pass CORTEX_PG_APP
CREATE EXTENSION IF NOT EXISTS vector;
CREATE ROLE cortex_app LOGIN PASSWORD :'app_pass';
CREATE SCHEMA cortex_app AUTHORIZATION cortex_app;
SQL
