#!/bin/sh
# creates the role the generated SQL runs as: SELECT on existing tables, nothing else.
# runs after 01-load-chinook.sh, so the tables exist when the grant is issued.
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v ro_password="$RO_PASSWORD" -v dbname="$POSTGRES_DB" <<'SQL'
CREATE ROLE querypilot_ro LOGIN PASSWORD :'ro_password';
GRANT CONNECT ON DATABASE :"dbname" TO querypilot_ro;
GRANT USAGE ON SCHEMA public TO querypilot_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO querypilot_ro;
SQL
