"""Heavy expressions and statistics over the whole table."""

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

# The heat index: how hot it feels, by Rothfusz's formula, in Fahrenheit.
F = "(temperature * 1.8 + 32.0)"
HEAT_INDEX = f"""(
    -42.379
    + 2.04901523 * {F}
    + 10.14333127 * humidity
    - 0.22475541 * {F} * humidity
    - 0.00683783 * {F} * {F}
    - 0.05481717 * humidity * humidity
    + 0.00122874 * {F} * {F} * humidity
    + 0.00085282 * {F} * humidity * humidity
    - 0.00000199 * {F} * {F} * humidity * humidity
)"""

# The dew point: the temperature at which dew would form, by Magnus's formula.
GAMMA = "(ln(humidity / 100.0) + (17.62 * temperature) / (243.12 + temperature))"
DEW_POINT = f"(243.12 * {GAMMA} / (17.62 - {GAMMA}))"

# How far a reading is from comfortable: 22 °C and 45% humidity.
COMFORT = """(
    sqrt(pow(temperature - 22.0, 2.0) + pow((humidity - 45.0) / 2.0, 2.0))
    * ln(pressure / 1000.0 + 1.0)
)"""

# A reading that looks wrong.
ANOMALY = """(
    (temperature > 30.0 AND humidity < 30.0)
    OR (pressure < 995.0 AND NOT rssi > -70)
    OR abs(voltage - 3.3) > 0.2
    OR errors > 2
)"""

QUERIES = {
    "heat_index_by_region": f"""
        SELECT region, avg({HEAT_INDEX}), max({HEAT_INDEX})
        FROM sensors
        GROUP BY region
    """,
    "dew_point_by_region_hour": f"""
        SELECT region, date_trunc('hour', ts), avg({DEW_POINT}), min({DEW_POINT}), max({DEW_POINT}),
            stddev(temperature)
        FROM sensors
        GROUP BY 1, 2
    """,
    "anomalies_by_region_day": f"""
        SELECT region, date_trunc('day', ts), count(*)
        FROM sensors
        WHERE {ANOMALY}
        GROUP BY 1, 2
    """,
    "correlations_by_region": """
        SELECT region, corr(temperature, humidity), covar_samp(pressure, voltage), stddev(rssi)
        FROM sensors
        GROUP BY region
    """,
    "least_comfortable_devices": f"""
        SELECT device, avg({COMFORT}) AS comfort
        FROM sensors
        GROUP BY device
        ORDER BY comfort DESC
        LIMIT 20
    """,
    "heat_index_quantiles": f"""
        SELECT region,
            percentile_cont(0.5) WITHIN GROUP (ORDER BY {HEAT_INDEX}),
            percentile_cont(0.99) WITHIN GROUP (ORDER BY {HEAT_INDEX})
        FROM sensors
        GROUP BY region
    """,
    "filtered_wide_aggregate": """
        SELECT count(*), sum(errors), avg(temperature * 1.8 + 32.0), min(pressure - 1013.25),
            max(abs(voltage - 3.3)), avg(sqrt(humidity)), stddev(rssi)
        FROM sensors
        WHERE temperature * humidity > 1000.0 AND pressure / voltage > 300.0
    """,
}

STEPS = [
    ingest("ingest", SCHEMA, sensors, 100_000_000, measured=False),
    # Statistics for the planner, which autovacuum would gather soon after the ingest anyway.
    statement("analyze", "ANALYZE sensors", measured=False),
    *queries(QUERIES),
]
