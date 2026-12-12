"""Ingest, then lookups by key and time, and simple aggregates."""

from datasets import sensors
from lib.steps import ingest, queries, statement

SCHEMA = """
    CREATE TABLE sensors (
        device text,
        ts timestamp,
        region text,
        temperature double precision,
        humidity double precision,
        pressure double precision,
        voltage double precision,
        rssi integer,
        errors integer,
        PRIMARY KEY (device, ts)
    )
"""

QUERIES = {
    "one_device_day": """
        SELECT ts, temperature, humidity
        FROM sensors
        WHERE device = 'D00042' AND ts >= '2025-01-03' AND ts < '2025-01-04'
    """,
    "all_devices_10min": """
        SELECT device, ts, temperature
        FROM sensors
        WHERE ts >= '2025-01-05 12:00:00' AND ts < '2025-01-05 12:10:00'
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
        SELECT DISTINCT ON (device) device, temperature
        FROM sensors
        ORDER BY device, ts DESC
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
    # Statistics for the planner, which autovacuum would gather soon after the ingest anyway.
    statement("analyze", "ANALYZE sensors", measured=False),
    *queries(QUERIES),
]
