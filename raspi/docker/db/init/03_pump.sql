-- Refill pump (Tank 2 -> Tank 1). Runs automatically on a NEW database (after 01 and 02).
-- For a database that already exists, run it once by hand:
--   cd ~/IoT-hydroponic-farm/raspi/docker
--   docker compose exec -T db psql -U farm -d farm < db/init/03_pump.sql
-- Safe to run more than once.

ALTER TABLE tank_readings ADD COLUMN IF NOT EXISTS pump_state  text;
ALTER TABLE tank_readings ADD COLUMN IF NOT EXISTS pump_mode   text;
ALTER TABLE tank_readings ADD COLUMN IF NOT EXISTS pump_locked boolean;
ALTER TABLE tank_readings ADD COLUMN IF NOT EXISTS pump_reason text;
ALTER TABLE tank_readings ADD COLUMN IF NOT EXISTS pump_run_s  integer;

-- Hourly pump summary, kept forever.
--   pump_min  ~ minutes the pump was ON in that hour (from the 5 s samples)
--   starts    number of times it switched ON
--   locked    whether it was locked at any point in that hour
CREATE MATERIALIZED VIEW IF NOT EXISTS pump_1h
WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
SELECT time_bucket(INTERVAL '1 hour', time) AS bucket,
       avg(CASE WHEN pump_state = 'ON' THEN 60.0 WHEN pump_state = 'OFF' THEN 0.0 END) AS pump_min,
       count(*) FILTER (WHERE reason = 'pump_on')  AS starts,
       bool_or(pump_locked)                         AS locked
FROM tank_readings
GROUP BY bucket
WITH NO DATA;

SELECT add_continuous_aggregate_policy('pump_1h',
    start_offset => INTERVAL '3 days', end_offset => INTERVAL '1 hour',
    schedule_interval => INTERVAL '30 minutes', if_not_exists => TRUE);

DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON pump_1h TO grafana_ro;
  END IF;
END $$;
