#!/usr/bin/env python3
"""
Generates the two Grafana dashboards (run again after editing, then restart Grafana or wait 60 s):

    dashboards/farm.json          Farm - Live     5 s refresh, last 6 h, raw 5 s data
    dashboards/farm-history.json  Farm - History  hourly averages, last 30 d (any range, kept forever)

    python3 make_dashboards.py
"""
import json
import os

DS = {"type": "grafana-postgresql-datasource", "uid": "farm-timescaledb"}
HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL_TZ = "Asia/Bangkok"          # day boundaries for the daily summary
_id = [0]


def nid():
    _id[0] += 1
    return _id[0]


def target(sql, fmt="time_series", ref="A"):
    return {"refId": ref, "datasource": DS, "editorMode": "code", "format": fmt,
            "rawQuery": True, "rawSql": " ".join(sql.split())}


def level_mappings():
    return [{"type": "value", "options": {
        "HIGH": {"text": "HIGH", "color": "green", "index": 0},
        "LOW": {"text": "LOW - refill", "color": "red", "index": 1}}}]


def pump_mappings():
    return [{"type": "value", "options": {
        "ON": {"text": "ON - filling", "color": "blue", "index": 0},
        "OFF": {"text": "OFF", "color": "green", "index": 1},
        "LOCKED": {"text": "LOCKED", "color": "red", "index": 2}}}]


def stat(title, sql, x, y, w=4, h=4, unit="none", decimals=None, thresholds=None,
         mappings=None, color_mode="value", text_field=False, desc=None):
    p = {
        "id": nid(), "type": "stat", "title": title, "datasource": DS,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": [target(sql, "table")],
        "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "/.*/" if text_field else "",
                                      "values": False},
                    "colorMode": color_mode, "graphMode": "none", "textMode": "value",
                    "justifyMode": "center", "orientation": "auto"},
        "fieldConfig": {"defaults": {"unit": unit, "mappings": mappings or [],
                                     "thresholds": {"mode": "absolute",
                                                    "steps": thresholds or [{"color": "blue", "value": None}]},
                                     "color": {"mode": "thresholds"}},
                        "overrides": []},
    }
    if text_field:  # hide the time column so the text value is shown
        p["fieldConfig"]["overrides"].append({"matcher": {"id": "byName", "options": "time"},
                                              "properties": [{"id": "custom.hidden", "value": True}]})
        p["transformations"] = [{"id": "organize", "options": {"excludeByName": {"time": True}}}]
    if decimals is not None:
        p["fieldConfig"]["defaults"]["decimals"] = decimals
    if desc:
        p["description"] = desc
    return p


def ts(title, sql, x, y, w=12, h=8, unit="none", right=None, interval=None, desc=None, stack=False):
    p = {
        "id": nid(), "type": "timeseries", "title": title, "datasource": DS,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": [target(sql)],
        "options": {"legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
                    "tooltip": {"mode": "multi", "sort": "none"}},
        "fieldConfig": {"defaults": {"unit": unit, "custom": {"lineWidth": 2, "fillOpacity": 8,
                                                              "spanNulls": 600000, "showPoints": "never"}},
                        "overrides": []},
    }
    for name, r_unit in (right or {}).items():
        p["fieldConfig"]["overrides"].append({"matcher": {"id": "byName", "options": name}, "properties": [
            {"id": "custom.axisPlacement", "value": "right"}, {"id": "unit", "value": r_unit}]})
    if interval:
        p["interval"] = interval
    if desc:
        p["description"] = desc
    return p


def row(title, y, collapsed=False):
    return {"id": nid(), "type": "row", "title": title, "collapsed": collapsed,
            "gridPos": {"x": 0, "y": y, "w": 24, "h": 1}, "panels": []}


def dashboard(uid, title, panels, time_from, refresh, links, variables=()):
    return {
        "uid": uid, "title": title, "tags": ["farm"], "timezone": "browser",
        "schemaVersion": 39, "version": 1, "editable": True, "graphTooltip": 1,
        "time": {"from": time_from, "to": "now"}, "refresh": refresh,
        "timepicker": {"refresh_intervals": ["5s", "10s", "30s", "1m", "5m", "15m", "1h"]},
        "templating": {"list": list(variables)}, "annotations": {"list": []},
        "links": links, "panels": panels,
    }


# =====================================================================  LIVE
_id[0] = 0
y = 0
live = [row("Now", y)]
y += 1
live += [
    stat("TDS", "SELECT time, tds_ppm AS \"TDS\" FROM tank_readings ORDER BY time DESC LIMIT 1",
         0, y, w=3, unit="ppm", decimals=0,
         thresholds=[{"color": "red", "value": None}, {"color": "green", "value": 300},
                     {"color": "red", "value": 900}],
         desc="Green between tank.tds_min_ppm and tds_max_ppm defaults (300-900). Edit the thresholds to match config.yaml."),
    stat("EC", "SELECT time, ec_us_cm AS \"EC\" FROM tank_readings ORDER BY time DESC LIMIT 1",
         3, y, w=3, unit="µS/cm", decimals=0),
    stat("Tank 1", "SELECT time, tank1_level AS \"Tank 1\" FROM tank_readings ORDER BY time DESC LIMIT 1",
         6, y, w=3, mappings=level_mappings(), color_mode="background", text_field=True),
    stat("Tank 2", "SELECT time, tank2_level AS \"Tank 2\" FROM tank_readings ORDER BY time DESC LIMIT 1",
         9, y, w=3, mappings=level_mappings(), color_mode="background", text_field=True),
    stat("Refill pump",
         "SELECT time, CASE WHEN pump_locked THEN 'LOCKED' ELSE pump_state END AS \"Pump\" FROM tank_readings "
         "WHERE pump_state IS NOT NULL ORDER BY time DESC LIMIT 1",
         12, y, w=3, mappings=pump_mappings(), color_mode="background", text_field=True,
         desc="Tank 2 -> Tank 1. LOCKED = stopped for safety; fix the cause, then send 'pump reset'."),
    stat("Rain", "SELECT time, rain AS \"Rain\" FROM tank_readings ORDER BY time DESC LIMIT 1",
         15, y, w=2, text_field=True, color_mode="background", mappings=[{"type": "value", "options": {
             "DRY": {"color": "green", "index": 0}, "LIGHT": {"color": "yellow", "index": 1},
             "RAIN": {"color": "orange", "index": 2}, "HEAVY": {"color": "red", "index": 3}}}]),
    stat("Tank node last seen", "SELECT EXTRACT(EPOCH FROM now() - max(time)) AS \"age\" FROM tank_readings",
         17, y, w=3, unit="s", decimals=0,
         thresholds=[{"color": "green", "value": None}, {"color": "orange", "value": 20},
                     {"color": "red", "value": 60}],
         desc="Seconds since the last tank reading. Red = ESP32-S3 offline or not sending."),
]
camera = {
    "id": nid(), "type": "text", "title": "Camera (latest frame + Gemini caption)",
    "gridPos": {"x": 20, "y": y, "w": 4, "h": 8},
    "options": {"mode": "html", "content":
                '<iframe src="http://${pi_host}:8081/view.html" '
                'style="width:100%;height:100%;border:0" title="camera"></iframe>'},
    "description": "Served by the camimg container (nginx/www/view.html, refreshes every 10 s). "
                   "Caption from Gemini (config ai block). Set the pi_host variable at the top of the dashboard.",
}
live.append(camera)
y += 4
live += [
    stat("Air temperature", "SELECT time, air_temp_c AS \"Air\" FROM weather_readings ORDER BY time DESC LIMIT 1",
         0, y, unit="celsius", decimals=1,
         thresholds=[{"color": "blue", "value": None}, {"color": "green", "value": 18},
                     {"color": "orange", "value": 32}, {"color": "red", "value": 36}]),
    stat("Humidity", "SELECT time, humidity_pct AS \"Humidity\" FROM weather_readings ORDER BY time DESC LIMIT 1",
         4, y, unit="percent", decimals=0,
         thresholds=[{"color": "orange", "value": None}, {"color": "green", "value": 40},
                     {"color": "orange", "value": 85}]),
    stat("Light", "SELECT time, light_lux AS \"Light\" FROM weather_readings ORDER BY time DESC LIMIT 1",
         8, y, w=3, unit="lux", decimals=0),
    stat("Pressure", "SELECT time, pressure_hpa AS \"Pressure\" FROM weather_readings ORDER BY time DESC LIMIT 1",
         11, y, w=3, unit="pressurehpa", decimals=1),
    stat("Waiting for cloud", "SELECT count(*) AS \"waiting\" FROM cloud_outbox WHERE sent_at IS NULL",
         14, y, w=3, decimals=0,
         thresholds=[{"color": "green", "value": None}, {"color": "orange", "value": 50},
                     {"color": "red", "value": 500}],
         desc="Items not yet written to DynamoDB. Grows while the internet is down, then drains."),
    stat("Pi sensors last seen", "SELECT EXTRACT(EPOCH FROM now() - max(time)) AS \"age\" FROM weather_readings",
         17, y, w=3, unit="s", decimals=0,
         thresholds=[{"color": "green", "value": None}, {"color": "orange", "value": 20},
                     {"color": "red", "value": 60}]),
]
y += 4
live.append(row("Recent (follows the time picker, 5 s data)", y))
y += 1
live += [
    ts("TDS and EC",
       "SELECT $__timeGroupAlias(time, $__interval), avg(tds_ppm) AS \"TDS\", avg(ec_us_cm) AS \"EC\" "
       "FROM tank_readings WHERE $__timeFilter(time) GROUP BY 1 ORDER BY 1",
       0, y, unit="ppm", right={"EC": "µS/cm"}),
    ts("Air temperature and humidity",
       "SELECT $__timeGroupAlias(time, $__interval), avg(air_temp_c) AS \"Temperature\", "
       "avg(humidity_pct) AS \"Humidity\" FROM weather_readings WHERE $__timeFilter(time) GROUP BY 1 ORDER BY 1",
       12, y, unit="celsius", right={"Humidity": "percent"}),
]
y += 8
live.append({
    "id": nid(), "type": "state-timeline", "title": "Tank levels and refill pump", "datasource": DS,
    "gridPos": {"x": 0, "y": y, "w": 12, "h": 6},
    "targets": [target("SELECT $__timeGroupAlias(time, $__interval), last(tank1_level, time) AS \"Tank 1\", "
                       "last(tank2_level, time) AS \"Tank 2\", "
                       "last(CASE WHEN pump_locked THEN 'LOCKED' ELSE pump_state END, time) AS \"Pump\" "
                       "FROM tank_readings WHERE $__timeFilter(time) "
                       "GROUP BY 1 ORDER BY 1")],
    "options": {"showValue": "never", "mergeValues": True, "rowHeight": 0.8,
                "legend": {"showLegend": False}},
    "fieldConfig": {"defaults": {"mappings": [{"type": "value", "options": {
                                     **level_mappings()[0]["options"], **pump_mappings()[0]["options"]}}],
                                 "color": {"mode": "thresholds"},
                                 "thresholds": {"mode": "absolute", "steps": [{"color": "grey", "value": None}]}},
                    "overrides": []},
})
live += [
    ts("Light", "SELECT $__timeGroupAlias(time, $__interval), avg(light_lux) AS \"Light\" "
       "FROM weather_readings WHERE $__timeFilter(time) GROUP BY 1 ORDER BY 1",
       12, y, w=6, h=6, unit="lux"),
    ts("Rain", "SELECT $__timeGroupAlias(time, $__interval), max(rain_pct) AS \"Rain\" "
       "FROM tank_readings WHERE $__timeFilter(time) GROUP BY 1 ORDER BY 1",
       18, y, w=6, h=6, unit="percent"),
]
y += 6
live.append({
    "id": nid(), "type": "table", "title": "Alerts and node status", "datasource": DS,
    "gridPos": {"x": 0, "y": y, "w": 24, "h": 7},
    "targets": [target("SELECT time AS \"Time\", kind AS \"Type\", node AS \"Node\", level AS \"Level\", "
                       "message AS \"Message\" FROM events WHERE $__timeFilter(time) ORDER BY time DESC LIMIT 200",
                       "table")],
    "options": {"showHeader": True, "cellHeight": "sm"},
    "fieldConfig": {"defaults": {}, "overrides": [
        {"matcher": {"id": "byName", "options": "Level"}, "properties": [
            {"id": "custom.cellOptions", "value": {"type": "color-text"}},
            {"id": "mappings", "value": [{"type": "value", "options": {
                "warning": {"color": "orange", "index": 0}, "offline": {"color": "red", "index": 1},
                "online": {"color": "green", "index": 2}, "info": {"color": "blue", "index": 3}}}]}]}]},
})

pi_host_var = {"name": "pi_host", "label": "Pi address (for camera)", "type": "textbox",
               "query": "raspberrypi.local", "current": {"text": "raspberrypi.local", "value": "raspberrypi.local"},
               "hide": 0}
LINK_HIST = [{"title": "History (hourly)", "type": "link", "url": "/d/farm-history", "icon": "dashboard",
              "keepTime": False}]
LINK_LIVE = [{"title": "Live", "type": "link", "url": "/d/farm-live", "icon": "dashboard", "keepTime": False}]

live_db = dashboard("farm-live", "Farm - Live", live, "now-6h", "5s", LINK_HIST, [pi_host_var])

# =====================================================================  HISTORY
_id[0] = 0
y = 0
hist = [row("Hourly averages - kept forever (pick any range: 7 d, 30 d, 1 y ...)", y)]
y += 1
H = dict(interval="1h")
hist += [
    ts("TDS (min / average / max)",
       "SELECT $__timeGroupAlias(bucket, $__interval), min(tds_min) AS \"Min\", avg(tds_avg) AS \"Average\", "
       "max(tds_max) AS \"Max\" FROM tank_1h WHERE $__timeFilter(bucket) GROUP BY 1 ORDER BY 1",
       0, y, unit="ppm", **H),
    ts("EC (average)",
       "SELECT $__timeGroupAlias(bucket, $__interval), avg(ec_avg) AS \"EC\" FROM tank_1h "
       "WHERE $__timeFilter(bucket) GROUP BY 1 ORDER BY 1",
       12, y, unit="µS/cm", **H),
]
y += 8
hist += [
    ts("Air temperature (min / average / max)",
       "SELECT $__timeGroupAlias(bucket, $__interval), min(temp_min) AS \"Min\", avg(temp_avg) AS \"Average\", "
       "max(temp_max) AS \"Max\" FROM weather_1h WHERE $__timeFilter(bucket) GROUP BY 1 ORDER BY 1",
       0, y, unit="celsius", **H),
    ts("Humidity and pressure",
       "SELECT $__timeGroupAlias(bucket, $__interval), avg(humidity_avg) AS \"Humidity\", "
       "avg(pressure_avg) AS \"Pressure\" FROM weather_1h WHERE $__timeFilter(bucket) GROUP BY 1 ORDER BY 1",
       12, y, unit="percent", right={"Pressure": "pressurehpa"}, **H),
]
y += 8
hist += [
    ts("Light (average / peak)",
       "SELECT $__timeGroupAlias(bucket, $__interval), avg(light_avg) AS \"Average\", max(light_max) AS \"Peak\" "
       "FROM weather_1h WHERE $__timeFilter(bucket) GROUP BY 1 ORDER BY 1",
       0, y, unit="lux", **H),
    ts("Tank level (% of time HIGH)",
       "SELECT $__timeGroupAlias(bucket, $__interval), avg(tank1_high_pct) AS \"Tank 1\", "
       "avg(tank2_high_pct) AS \"Tank 2\" FROM tank_1h WHERE $__timeFilter(bucket) GROUP BY 1 ORDER BY 1",
       12, y, unit="percent", desc="100 % = full the whole time, 0 % = LOW the whole time.", **H),
]
y += 8
hist += [
    ts("Rain (peak per period)",
       "SELECT $__timeGroupAlias(bucket, $__interval), max(rain_pct_max) AS \"Rain\" FROM tank_1h "
       "WHERE $__timeFilter(bucket) GROUP BY 1 ORDER BY 1",
       0, y, unit="percent", **H),
    ts("Tank node WiFi signal",
       "SELECT $__timeGroupAlias(bucket, $__interval), avg(rssi_avg) AS \"RSSI\" FROM tank_1h "
       "WHERE $__timeFilter(bucket) GROUP BY 1 ORDER BY 1",
       12, y, unit="dBm", **H),
]
y += 8
hist.append(ts("Refill pump (minutes ON, starts)",
       "SELECT $__timeGroupAlias(bucket, $__interval), sum(pump_min) AS \"Minutes ON\", "
       "sum(starts) AS \"Starts\" FROM pump_1h WHERE $__timeFilter(bucket) GROUP BY 1 ORDER BY 1",
       0, y, w=24, unit="m", right={"Starts": "none"},
       desc="A sudden rise in starts or minutes can mean a leak in Tank 1 or a float problem.", **H))
y += 8
hist.append({
    "id": nid(), "type": "table", "title": "Daily summary", "datasource": DS,
    "gridPos": {"x": 0, "y": y, "w": 24, "h": 9},
    "targets": [target(
        f"SELECT time_bucket('1 day', t.bucket, '{LOCAL_TZ}') AS \"Day\", round(avg(t.tds_avg)::numeric, 0) AS \"TDS avg\", "
        "round(min(t.tds_min)::numeric, 0) AS \"TDS min\", round(max(t.tds_max)::numeric, 0) AS \"TDS max\", "
        "round(avg(t.tank1_high_pct)::numeric, 0) AS \"Tank 1 HIGH %\", "
        "round(avg(t.tank2_high_pct)::numeric, 0) AS \"Tank 2 HIGH %\", "
        "round(max(t.rain_pct_max)::numeric, 0) AS \"Rain max %\", "
        "round(avg(w.temp_avg)::numeric, 1) AS \"Temp avg\", round(max(w.temp_max)::numeric, 1) AS \"Temp max\", "
        "round(avg(w.humidity_avg)::numeric, 0) AS \"Humidity avg\", "
        "round(sum(p.pump_min)::numeric, 0) AS \"Pump min\", sum(p.starts) AS \"Pump starts\" "
        "FROM tank_1h t LEFT JOIN weather_1h w ON w.bucket = t.bucket LEFT JOIN pump_1h p ON p.bucket = t.bucket "
        "WHERE $__timeFilter(t.bucket) GROUP BY 1 ORDER BY 1 DESC", "table")],
    "options": {"showHeader": True, "cellHeight": "sm"},
    "fieldConfig": {"defaults": {}, "overrides": []},
})

hist_db = dashboard("farm-history", "Farm - History", hist, "now-30d", "5m", LINK_LIVE)

if __name__ == "__main__":
    out = os.path.join(HERE, "dashboards")
    os.makedirs(out, exist_ok=True)
    for name, d in (("farm.json", live_db), ("farm-history.json", hist_db)):
        with open(os.path.join(out, name), "w") as f:
            json.dump(d, f, indent=2, ensure_ascii=False)
        print(f"wrote dashboards/{name} ({len(d['panels'])} panels)")
