"""IoT sensors: 10,000 devices reporting over one week, keyed by (device, ts).

Devices report in rounds: once each per round, each at its own moment in the round. So however
many rows there are, they span the same week, and come out in time order, as they'd arrive.
"""

import numpy as np

TABLE = "sensors"

DEVICES = 10_000
REGIONS = ["lisbon", "porto", "madrid", "paris", "berlin", "rome", "vienna", "dublin", "oslo", "warsaw"]
START_MS = int(np.datetime64("2025-01-01T00:00:00", "ms").astype(np.int64))  # in ms since 1970
WEEK_MS = 7 * 24 * 3600 * 1000
DAY_MS = 24 * 3600 * 1000

# Each column, and its type as OakDB's ingest sends it.
COLUMNS = [("device", "text"), ("ts", "time_ms"), ("region", "text"), ("temperature", "f64"),
           ("humidity", "f64"), ("pressure", "f64"), ("voltage", "f64"), ("rssi", "i32"),
           ("errors", "u32")]


def generate(rows: int, csv_path, npz_path) -> None:
    """Writes the rows as NumPy arrays, for OakDB's ingest, and as CSV, for the SQL databases."""
    readings = make_readings(rows)
    np.savez(npz_path, **readings)
    write_csv(as_columns(readings), csv_path)


def columns(npz_path) -> dict:
    """The columns, as OakDB's ingest sends them."""
    return as_columns(np.load(npz_path))


def make_readings(rows: int) -> dict:
    """The readings as numbers, from a fixed seed, so every run gets the same."""
    random = np.random.default_rng(42)
    if rows <= 0 or rows % DEVICES:
        raise ValueError(f"rows must be a positive multiple of {DEVICES:,}, one per device per round")
    rounds = rows // DEVICES
    round_ms = WEEK_MS // rounds

    # Each device's moment within a round. Taking the devices in that order makes every round,
    # and so every row, come out in time order.
    moment = random.integers(0, round_ms, DEVICES)
    devices = np.argsort(moment)
    ts = START_MS + np.arange(rounds)[:, None] * round_ms + moment[devices]  # one row per round
    shape = ts.shape

    # Each device has its own climate, warmer and drier by day, plus noise in every reading.
    day = np.sin((ts - START_MS) / DAY_MS * 2 * np.pi)
    usual_temperature = random.uniform(5, 30, DEVICES)[devices]
    usual_humidity = random.uniform(25, 85, DEVICES)[devices]
    readings = {
        "device": np.broadcast_to(devices.astype(np.uint16), shape),
        "ts": ts,
        "temperature": cents(usual_temperature + 5 * day + random.normal(0, 0.5, shape)),
        "humidity": cents(np.clip(usual_humidity - 10 * day + random.normal(0, 3, shape), 1, 100)),
        "pressure": cents(random.normal(1013, 8, shape)),
        "voltage": cents(random.normal(3.3, 0.1, shape)),
        "rssi": random.integers(-100, -39, shape, dtype=np.int32),  # signal strength, in dBm
        "errors": random.poisson(0.05, shape).astype(np.uint32),
    }
    # Round after round, as one long column each.
    return {name: values.ravel() for name, values in readings.items()}


def as_columns(readings) -> dict:
    """The readings with devices and regions as names. A device's region never changes."""
    devices = readings["device"]
    names = np.array([f"D{i:05d}" for i in range(DEVICES)], dtype=object)
    return {
        "device": names[devices],
        "ts": readings["ts"].astype(np.uint64),
        "region": np.array(REGIONS, dtype=object)[devices % len(REGIONS)],
        **{name: readings[name] for name in ("temperature", "humidity", "pressure", "voltage", "rssi", "errors")},
    }


def write_csv(columns: dict, path) -> None:
    """Writes the columns as CSV, with a header, a million rows at a time to bound the memory used."""
    def text(kind: str, values):
        if kind == "time_ms":
            return np.datetime_as_string(values.astype(np.int64).astype("datetime64[ms]"), unit="ms")
        if kind == "f64":
            return np.char.mod("%.2f", values)
        return values.astype(str)

    with open(path, "w") as f:
        f.write(",".join(name for name, _ in COLUMNS) + "\n")
        for start in range(0, len(columns["ts"]), 1_000_000):
            fields = [text(kind, columns[name][start:start + 1_000_000]) for name, kind in COLUMNS]
            f.write("\n".join(",".join(row) for row in zip(*fields)) + "\n")


def cents(x):
    """x rounded to 2 decimals. Cents over 100 is the double nearest the value written with 2
    decimals, so the databases reading the CSV and OakDB's ingest get the same values."""
    return np.rint(x * 100) / 100
