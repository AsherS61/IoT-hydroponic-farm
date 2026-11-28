#!/bin/bash
# Read-only login for Grafana (password from GRAFANA_DB_PASSWORD in docker/.env).
# Runs once, on the database's first start.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v pw="$GRAFANA_DB_PASSWORD" <<'SQL'
SELECT 'CREATE ROLE grafana_ro LOGIN'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') \gexec
ALTER ROLE grafana_ro WITH PASSWORD :'pw';
GRANT CONNECT ON DATABASE farm TO grafana_ro;
GRANT USAGE ON SCHEMA public TO grafana_ro;
GRANT SELECT ON tank_readings, weather_readings, events, tank_1h, weather_1h TO grafana_ro;
-- sync status panel: counts only, no item contents needed, but SELECT is simplest
GRANT SELECT ON cloud_outbox TO grafana_ro;
SQL
