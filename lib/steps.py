"""The steps a workload is made of, run in order on a fresh instance of a database.

A measured step records its metrics; an unmeasured one only prepares the next, as gathering
statistics before queries.
"""

from dataclasses import dataclass


@dataclass
class Step:
    name: str
    kind: str  # "ingest", "query" or "statement"
    sql: str
    measured: bool
    data: object = None  # for an ingest: the dataset's module, from datasets/
    rows: int = 0  # for an ingest: how many rows of it


def ingest(name: str, schema: str, data, rows: int, measured: bool = True) -> Step:
    """Creates a table with schema, then ingests rows of a dataset into it with the database's bulk
    path. Measured: the seconds until the data is durable, and the bytes stored after."""
    return Step(name, "ingest", schema, measured, data, rows)


def query(name: str, sql: str) -> Step:
    """Runs sql. Measured: the seconds until the client has received its last row."""
    return Step(name, "query", sql, True)


def statement(name: str, sql: str, measured: bool = True) -> Step:
    """Runs sql that returns no rows, as ANALYZE. Measured: its seconds."""
    return Step(name, "statement", sql, measured)


def queries(named: dict[str, str], suffix: str = "") -> list[Step]:
    """A measured query step for each sql in named, its name followed by suffix."""
    return [query(name + suffix, sql) for name, sql in named.items()]
