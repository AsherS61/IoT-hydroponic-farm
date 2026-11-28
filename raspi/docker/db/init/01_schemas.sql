-- IoT hydroponic farm schema (TimescaleDB). Runs once, on the database's first start.
-- Re-running is safe: every statement is IF NOT EXISTS / if_not_exists.
--
--   tank_readings     5 s rows from the ESP32-S3 tank node (floats, TDS/EC, rain)
--   weather_readings  5 s rows from the Pi's I2C sensors (BH1750, AHT20, BMP280)
--   events            node online/offline + alerts
--   cloud_outbox      items waiting to be written to DynamoDB (hydro_readings)
--   tank_1h, weather_1h   hourly averages, kept forever (history panels)
--
-- Retention: raw rows 90 days, events 365 days, hourly averages forever.
-- Compression: raw chunks older than 7 days (~10x smaller).

CREATE EXTENSION IF NOT EXISTS timescaledb;

-- ---------------------------------------------------------------- raw data
CREATE TABLE IF NOT EXISTS tank_readings (
    time          timestamptz NOT NULL,
    tds_ppm       real,
    ec_us_cm      real,
    tds_v         real,
    k_value       real,
    tank1_level   text,          -- HIGH | LOW
    tank1_switch  text,          -- CLOSED | OPEN
    tank2_level   text,
    tank2_switch  text,
    rain          text,          -- DRY | LIGHT | RAIN | HEAVY
    rain_pct      real,
    rain_mv       integer,
    rain_do       text,          -- WET | DRY
    pump_state    text,          -- ON | OFF   (refill pump Tank 2 -> Tank 1)
    pump_mode     text,          -- AUTO | OFF
    pump_locked   boolean,
    pump_reason   text,          -- auto_low | manual | full | source_empty | timeout | too_many_runs | ...
    pump_run_s    integer,
    reason        text,          -- interval | tank1_change | tank2_change | pump_on | pump_off
    rssi          integer,
    uptime_s      bigint
);
SELECT create_hypertable('tank_readings', by_range('time', INTERVAL '7 days'), if_not_exists => TRUE);
-- (create_hypertable already adds an index on time DESC)

CREATE TABLE IF NOT EXISTS weather_readings (
    time          timestamptz NOT NULL,
    light_lux     real,
    air_temp_c    real,
    humidity_pct  real,
    pressure_hpa  real
);
SELECT create_hypertable('weather_readings', by_range('time', INTERVAL '7 days'), if_not_exists => TRUE);

CREATE TABLE IF NOT EXISTS events (
    time     timestamptz NOT NULL,
    kind     text NOT NULL,      -- status | alert
    node     text,               -- tank | camera | pi
    level    text,               -- info | warning (alerts) ; online | offline (status)
    message  text
);
SELECT create_hypertable('events', by_range('time', INTERVAL '30 days'), if_not_exists => TRUE);

-- ---------------------------------------------------------------- DynamoDB outbox
-- One row per item for DynamoDB table hydro_readings (partition key topic, sort key ts).
-- Written in the same transaction as the readings, deleted 7 days after it was sent.
CREATE TABLE IF NOT EXISTS cloud_outbox (
    id        bigserial PRIMARY KEY,
    topic     text NOT NULL,     -- e.g. hydro/water   -> DynamoDB partition key
    ts        text NOT NULL,     -- e.g. 2026-11-28T08:58:00.123456Z -> sort key
    item      jsonb NOT NULL,    -- the other attributes
    created   timestamptz NOT NULL DEFAULT now(),
    sent_at   timestamptz,       -- NULL = still waiting
    attempts  integer NOT NULL DEFAULT 0,
    last_error text
);
CREATE INDEX IF NOT EXISTS cloud_outbox_pending_idx ON cloud_outbox (id) WHERE sent_at IS NULL;

-- ---------------------------------------------------------------- hourly averages
-- materialized_only = false: the newest, not-yet-materialized hour is computed live,
-- so history panels always reach "now".
CREATE MATERIALIZED VIEW IF NOT EXISTS tank_1h
WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
SELECT time_bucket(INTERVAL '1 hour', time) AS bucket,
       avg(tds_ppm)   AS tds_avg,
       min(tds_ppm)   AS tds_min,
       max(tds_ppm)   AS tds_max,
       avg(ec_us_cm)  AS ec_avg,
       avg(rain_pct)  AS rain_pct_avg,
       max(rain_pct)  AS rain_pct_max,
       avg(CASE WHEN tank1_level = 'HIGH' THEN 100.0 WHEN tank1_level = 'LOW' THEN 0.0 END) AS tank1_high_pct,
       avg(CASE WHEN tank2_level = 'HIGH' THEN 100.0 WHEN tank2_level = 'LOW' THEN 0.0 END) AS tank2_high_pct,
       avg(rssi)      AS rssi_avg,
       count(*)       AS samples
FROM tank_readings
GROUP BY bucket
WITH NO DATA;

CREATE MATERIALIZED VIEW IF NOT EXISTS weather_1h
WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
SELECT time_bucket(INTERVAL '1 hour', time) AS bucket,
       avg(light_lux)    AS light_avg,
       max(light_lux)    AS light_max,
       avg(air_temp_c)   AS temp_avg,
       min(air_temp_c)   AS temp_min,
       max(air_temp_c)   AS temp_max,
       avg(humidity_pct) AS humidity_avg,
       avg(pressure_hpa) AS pressure_avg,
       count(*)          AS samples
FROM weather_readings
GROUP BY bucket
WITH NO DATA;

-- Refresh the last 3 days every 30 min (well inside the 90-day raw retention,
-- so dropping old raw rows never erases hourly averages).
SELECT add_continuous_aggregate_policy('tank_1h',
    start_offset => INTERVAL '3 days', end_offset => INTERVAL '1 hour',
    schedule_interval => INTERVAL '30 minutes', if_not_exists => TRUE);
SELECT add_continuous_aggregate_policy('weather_1h',
    start_offset => INTERVAL '3 days', end_offset => INTERVAL '1 hour',
    schedule_interval => INTERVAL '30 minutes', if_not_exists => TRUE);

-- ---------------------------------------------------------------- compression + retention
ALTER TABLE tank_readings    SET (timescaledb.compress, timescaledb.compress_orderby = 'time DESC');
ALTER TABLE weather_readings SET (timescaledb.compress, timescaledb.compress_orderby = 'time DESC');
SELECT add_compression_policy('tank_readings',    INTERVAL '7 days', if_not_exists => TRUE);
SELECT add_compression_policy('weather_readings', INTERVAL '7 days', if_not_exists => TRUE);

SELECT add_retention_policy('tank_readings',    INTERVAL '90 days',  if_not_exists => TRUE);
SELECT add_retention_policy('weather_readings', INTERVAL '90 days',  if_not_exists => TRUE);
SELECT add_retention_policy('events',           INTERVAL '365 days', if_not_exists => TRUE);
