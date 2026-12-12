"""Ingest, then lookups by key and time, and simple aggregates."""

from datasets import sensors
from lib.steps import ingest, queries

SCHEMA = """
    CREATE TABLE sensors (
        device TEXT(8) INLINE,
        ts TIME(ms) DELTA,
        region TEXT(8) INLINE,
        temperature f64,
        humidity f64,
        pressure f64,
        voltage f64,
        rssi i32,
        errors u32
    )
    KEY (device, ts) COLUMNAR;
"""

QUERIES = {
    "one_device_day": """
        SELECT ts, temperature, humidity
        FROM sensors
        WHERE device = 'D00042' AND ts >= date('2025-01-03') AND ts < date('2025-01-04');
    """,
    "all_devices_10min": """
        SELECT device, ts, temperature
        FROM sensors
        WHERE ts >= date('2025-01-05 12:00:00') AND ts < date('2025-01-05 12:10:00');
    """,
    "avg_per_device": """
        SELECT device, avg(temperature)
        FROM sensors
        GROUP BY device;
    """,
    "hourly": """
        SELECT bucket(ts, 3600000), avg(temperature), max(humidity)
        FROM sensors
        GROUP BY bucket(ts, 3600000);
    """,
    "last_per_device": """
        SELECT device, last(temperature)
        FROM sensors
        GROUP BY device;
    """,
    "errors_by_region": """
        SELECT region, count(), sum(errors)
        FROM sensors
        WHERE errors > 0
        GROUP BY region;
    """,
    "key_order_limit": """
        SELECT *
        FROM sensors
        ORDER BY device, ts
        LIMIT 100;
    """,
    "count": """
        SELECT count()
        FROM sensors;
    """,
}

STEPS = [
    ingest("ingest", SCHEMA, sensors, 1_000_000),
    *queries(QUERIES),
]
