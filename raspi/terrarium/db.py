"""
Local TimescaleDB store + DynamoDB sync for the receiver.

  Store.add_tank / add_weather / add_event / outbox   -> buffered in memory (thread-safe)
  writer thread  every db.flush_interval_s            -> one transaction per batch
  sync thread    every db.sync_interval_s             -> cloud_outbox -> DynamoDB BatchWriteItem

Nothing is lost when the database or the internet is down:
  - DB down:       rows stay in memory (up to db.max_buffer_rows) and are written when it is back
  - internet down: items stay in cloud_outbox and are sent when it is back (oldest first)
Re-sending is safe: the DynamoDB key (topic, ts) is fixed per item, so a retry overwrites.

config.yaml:
    db:
      enabled: true
      host: 127.0.0.1
      port: 5432
      dbname: farm
      user: farm
      password_env: FARM_DB_PASSWORD     # or password: "..." (not recommended)
      flush_interval_s: 5                # dashboard delay vs. SD writes
      cloud_sync: outbox                 # outbox = DB -> DynamoDB (boto3) | mqtt = old IoT bridge path
      sync_interval_s: 10
    cloud:
      dynamodb_table: hydro_readings
      dynamodb_region: ap-southeast-1
      topic_prefix: "hydro/"             # topic = prefix + kind  (hydro/water, hydro/env, ...)
      ts_format: iso                     # iso = 2026-11-28T08:58:00.123456Z | epoch_ms = 1764320280123

IAM permission needed (same user as the S3 uploads): dynamodb:BatchWriteItem on the table.
"""
from __future__ import annotations

import collections
import json
import os
import threading
import time
from datetime import datetime, timezone
from decimal import Decimal

TANK_COLS = ["tds_ppm", "ec_us_cm", "tds_v", "k_value",
             "tank1_level", "tank1_switch", "tank2_level", "tank2_switch",
             "rain", "rain_pct", "rain_mv", "rain_do",
             "pump_state", "pump_mode", "pump_locked", "pump_reason", "pump_run_s",
             "reason", "rssi", "uptime_s"]
WEATHER_COLS = ["light_lux", "air_temp_c", "humidity_pct", "pressure_hpa"]

SQL = {
    "tank": f"INSERT INTO tank_readings (time, {', '.join(TANK_COLS)}) "
            f"VALUES (%s, {', '.join(['%s'] * len(TANK_COLS))})",
    "weather": f"INSERT INTO weather_readings (time, {', '.join(WEATHER_COLS)}) "
               f"VALUES (%s, {', '.join(['%s'] * len(WEATHER_COLS))})",
    "event": "INSERT INTO events (time, kind, node, level, message) VALUES (%s, %s, %s, %s, %s)",
    "outbox": "INSERT INTO cloud_outbox (topic, ts, item) VALUES (%s, %s, %s)",
}
BATCH = 25                       # DynamoDB BatchWriteItem maximum


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def utcnow():
    return datetime.now(timezone.utc)


def to_dynamo(v):
    """Python value -> something boto3's TypeSerializer accepts (floats must be Decimal)."""
    if isinstance(v, bool) or v is None or isinstance(v, str):
        return v
    if isinstance(v, (int, float)):
        if isinstance(v, float) and (v != v or v in (float("inf"), float("-inf"))):
            return None                          # NaN/inf are not allowed in DynamoDB
        return Decimal(str(v))
    if isinstance(v, dict):
        return {k: to_dynamo(x) for k, x in v.items() if x is not None}
    if isinstance(v, (list, tuple)):
        return [to_dynamo(x) for x in v]
    return str(v)


class Store:
    @staticmethod
    def configured(cfg):
        return bool((cfg.get("db") or {}).get("enabled"))

    def __init__(self, cfg):
        d = cfg.get("db") or {}
        c = cfg.get("cloud") or {}
        self.cfg = cfg
        password = os.environ.get(d.get("password_env") or "FARM_DB_PASSWORD") or d.get("password")
        self.conninfo = {
            "host": d.get("host", "127.0.0.1"),
            "port": int(d.get("port", 5432)),
            "dbname": d.get("dbname", "farm"),
            "user": d.get("user", "farm"),
            "password": password,
            "connect_timeout": 5,
            "application_name": "farm-receiver",
        }
        self.flush_interval = float(d.get("flush_interval_s", 5))
        self.max_buffer = int(d.get("max_buffer_rows", 50000))
        self.sync_interval = float(d.get("sync_interval_s", 10))
        self.sync_enabled = bool(c.get("enabled")) and d.get("cloud_sync", "outbox") == "outbox"
        self.table = c.get("dynamodb_table", "hydro_readings")
        self.region = c.get("dynamodb_region") or c.get("s3_region", "ap-southeast-1")
        self.topic_prefix = c.get("topic_prefix", "hydro/")
        self.ts_format = c.get("ts_format", "iso")

        self._buf = collections.deque()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._threads = []
        self._dropped = 0
        self.db_ok = None                # None = not tried yet
        self.cloud_ok = None
        self.pending = 0                 # cloud_outbox rows not yet sent (last count)
        self._dynamo = None

    # ------------------------------------------------------------ public API
    def start(self):
        try:
            import psycopg  # noqa: F401
        except ImportError:
            print(f"[{now_str()}] [DB] psycopg missing -> local DB off (pip install 'psycopg[binary]')")
            return False
        if not self.conninfo["password"]:
            print(f"[{now_str()}] [DB] no password: set FARM_DB_PASSWORD (see docker/.env)")
        for name, fn in (("db-writer", self._writer_loop),) + (
                (("dynamo-sync", self._sync_loop),) if self.sync_enabled else ()):
            t = threading.Thread(target=fn, name=name, daemon=True)
            t.start()
            self._threads.append(t)
        print(f"Local DB   -> {self.conninfo['host']}:{self.conninfo['port']}/{self.conninfo['dbname']}"
              f" (flush every {self.flush_interval:g} s)")
        if self.sync_enabled:
            print(f"Cloud sync -> DynamoDB {self.table} ({self.region}) via cloud_outbox")
        return True

    def close(self, timeout=10):
        """Flush what is buffered, then stop the threads."""
        self._stop.set()
        self._wake.set()
        for t in self._threads:
            t.join(timeout)

    def add_tank(self, row, t=None):
        self._put(("tank", (t or utcnow(),) + tuple(row.get(k) for k in TANK_COLS)))

    def add_weather(self, row, t=None):
        if any(row.get(k) is not None for k in WEATHER_COLS):
            self._put(("weather", (t or utcnow(),) + tuple(row.get(k) for k in WEATHER_COLS)))

    def add_event(self, kind, node, level, message=None, t=None):
        self._put(("event", (t or utcnow(), kind, node, level, message)))

    def outbox(self, kind, item, t=None):
        """Queue one DynamoDB item (topic = prefix + kind). Returns True (accepted)."""
        t = t or utcnow()
        topic = self.topic_prefix + kind
        body = {k: v for k, v in item.items() if v is not None and k not in ("topic", "ts")}
        self._put(("outbox", (topic, self.make_ts(t), json.dumps(body, default=str))))
        return True

    def make_ts(self, t):
        t = t.astimezone(timezone.utc)
        if self.ts_format == "epoch_ms":
            return str(int(t.timestamp() * 1000))
        return t.strftime("%Y-%m-%dT%H:%M:%S.%fZ")

    # ------------------------------------------------------------ buffer
    def _put(self, entry):
        with self._lock:
            self._buf.append(entry)
            while len(self._buf) > self.max_buffer:   # DB down for a long time
                self._buf.popleft()
                self._dropped += 1

    def _take_all(self):
        with self._lock:
            items = list(self._buf)
            self._buf.clear()
            dropped, self._dropped = self._dropped, 0
        return items, dropped

    def _put_back(self, items):
        with self._lock:
            self._buf.extendleft(reversed(items))
            while len(self._buf) > self.max_buffer:
                self._buf.popleft()
                self._dropped += 1

    # ------------------------------------------------------------ writer thread
    def _connect(self):
        import psycopg
        return psycopg.connect(**self.conninfo)

    def _writer_loop(self):
        conn = None
        while True:
            stopping = self._stop.is_set()
            items, dropped = self._take_all()
            if dropped:
                print(f"[{now_str()}] [DB] buffer full: dropped {dropped} oldest rows")
            if items:
                try:
                    if conn is None or conn.closed:
                        conn = self._connect()
                    self._write(conn, items)
                    if self.db_ok is not True:
                        print(f"[{now_str()}] [DB] connected, writing ({len(items)} rows in first batch)")
                    self.db_ok = True
                except Exception as e:
                    if self.db_ok is not False:
                        print(f"[{now_str()}] [DB] write failed ({e.__class__.__name__}: {e}); "
                              f"keeping rows in memory and retrying")
                    self.db_ok = False
                    self._put_back(items)
                    try:
                        if conn is not None:
                            conn.close()
                    except Exception:
                        pass
                    conn = None
            if stopping:
                break
            self._stop.wait(self.flush_interval)
        if conn is not None:
            conn.close()

    @staticmethod
    def _write(conn, items):
        groups = collections.defaultdict(list)
        for kind, values in items:
            groups[kind].append(values)
        with conn.transaction():                 # readings + outbox commit together
            with conn.cursor() as cur:
                for kind in ("tank", "weather", "event", "outbox"):
                    if groups.get(kind):
                        cur.executemany(SQL[kind], groups[kind])

    # ------------------------------------------------------------ DynamoDB sync thread
    def _client(self):
        if self._dynamo is None:
            import boto3
            self._dynamo = boto3.client("dynamodb", region_name=self.region)
        return self._dynamo

    def _serialize(self, topic, ts, item):
        from boto3.dynamodb.types import TypeSerializer
        ser = TypeSerializer()
        body = to_dynamo(item)
        body["topic"], body["ts"] = topic, ts
        return {k: ser.serialize(v) for k, v in body.items() if v is not None}

    def sync_once(self, conn):
        """Send one batch. Returns number of items confirmed by DynamoDB."""
        with conn.cursor() as cur:
            cur.execute("SELECT id, topic, ts, item FROM cloud_outbox WHERE sent_at IS NULL "
                        "ORDER BY id LIMIT %s", (BATCH,))
            rows = cur.fetchall()
        conn.commit()
        if not rows:
            return 0

        # BatchWriteItem rejects two items with the same key in one call: keep the newest
        by_key = {}
        for rid, topic, ts, item in rows:
            by_key.setdefault((topic, ts), []).append((rid, item))
        requests = [{"PutRequest": {"Item": self._serialize(k[0], k[1], v[-1][1])}}
                    for k, v in by_key.items()]

        try:
            resp = self._client().batch_write_item(RequestItems={self.table: requests})
        except Exception as e:
            with conn.cursor() as cur:
                cur.execute("UPDATE cloud_outbox SET attempts = attempts + 1, last_error = %s "
                            "WHERE id = ANY(%s)", (str(e)[:500], [r[0] for r in rows]))
            conn.commit()
            raise

        unprocessed = {(it["PutRequest"]["Item"]["topic"]["S"], it["PutRequest"]["Item"]["ts"]["S"])
                       for it in resp.get("UnprocessedItems", {}).get(self.table, [])}
        ok_ids = [rid for key, lst in by_key.items() if key not in unprocessed for rid, _ in lst]
        retry_ids = [rid for key, lst in by_key.items() if key in unprocessed for rid, _ in lst]
        with conn.cursor() as cur:
            if ok_ids:
                cur.execute("UPDATE cloud_outbox SET sent_at = now() WHERE id = ANY(%s)", (ok_ids,))
            if retry_ids:
                cur.execute("UPDATE cloud_outbox SET attempts = attempts + 1, "
                            "last_error = 'unprocessed (throttled)' WHERE id = ANY(%s)", (retry_ids,))
        conn.commit()
        return len(ok_ids)

    def _count_pending(self, conn):
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM cloud_outbox WHERE sent_at IS NULL")
            n = cur.fetchone()[0]
        conn.commit()
        return n

    def _cleanup(self, conn):
        with conn.cursor() as cur:
            cur.execute("DELETE FROM cloud_outbox WHERE sent_at < now() - INTERVAL '7 days'")
        conn.commit()

    def _sync_loop(self):
        conn = None
        backoff = self.sync_interval
        last_cleanup = 0.0
        while not self._stop.is_set():
            wait = self.sync_interval
            try:
                if conn is None or conn.closed:
                    conn = self._connect()
                sent = self.sync_once(conn)
                self.pending = self._count_pending(conn)
                if sent and self.cloud_ok is not True:
                    print(f"[{now_str()}] [CLOUD] DynamoDB OK ({self.pending} items still waiting)")
                if sent:
                    self.cloud_ok = True
                backoff = self.sync_interval
                if sent == BATCH and self.pending:   # catching up after an outage
                    wait = 0.2
                if time.monotonic() - last_cleanup > 3600:
                    self._cleanup(conn)
                    last_cleanup = time.monotonic()
            except Exception as e:
                name = e.__class__.__name__
                if "psycopg" in type(e).__module__:
                    try:
                        conn.close()
                    except Exception:
                        pass
                    conn = None
                elif self.cloud_ok is not False:
                    print(f"[{now_str()}] [CLOUD] DynamoDB write failed ({name}: {str(e)[:200]}); "
                          f"items stay in cloud_outbox and will be retried")
                    self.cloud_ok = False
                backoff = min(backoff * 2, 300)       # up to 5 min between retries
                wait = backoff
            self._stop.wait(wait)
        if conn is not None:
            conn.close()
