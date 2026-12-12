"""Ingest, then lookups by key and time, and simple aggregates."""

from datasets import sensors
from lib.steps import ingest, queries

SCHEMA = """
    CREATE TABLE sensors (
        device VARCHAR,
        ts TIMESTAMP,
        region VARCHAR,
        temperature DOUBLE,
        humidity DOUBLE,
        pressure DOUBLE,
        voltage DOUBLE,
        rssi INTEGER,
        errors UINTEGER,
        PRIMARY KEY (device, ts)
    )
"""

QUERIES = {
    "one_device_day": """
        SELECT ts, temperature, humidity
        FROM sensors
        WHERE device = 'D00042' AND ts >= TIMESTAMP '2025-01-03' AND ts < TIMESTAMP '2025-01-04'
    """,
    "all_devices_10min": """
        SELECT device, ts, temperature
        FROM sensors
        WHERE ts >= TIMESTAMP '2025-01-05 12:00:00' AND ts < TIMESTAMP '2025-01-05 12:10:00'
    """,
    "avg_per_device": """
        SELECT device, avg(temperature)
        FROM sensors
        GROUP BY device
    """,
    "hourly": """
        SELECT date_trunc('hour', ts), avg(temperature), max(humidity)
        FROM sensors
        GROUP BY 1
    """,
    "last_per_device": """
        SELECT device, arg_max(temperature, ts)
        FROM sensors
        GROUP BY device
    """,
    "errors_by_region": """
        SELECT region, count(*), sum(errors)
        FROM sensors
        WHERE errors > 0
        GROUP BY region
    """,
    "key_order_limit": """
        SELECT *
        FROM sensors
        ORDER BY device, ts
        LIMIT 100
    """,
    "count": """
        SELECT count(*)
        FROM sensors
    """,
}

STEPS = [
    ingest("ingest", SCHEMA, sensors, 1_000_000),
    *queries(QUERIES),
]
