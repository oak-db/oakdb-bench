"""DuckDB, embedded in a worker process (worker_duckdb.py) that runs the version measured.

Each version lives in its own virtualenv, as one process can only load one. Queries are timed
here, around the worker's answer, so like the other databases they include talking to it.
"""

import json
import subprocess
import sys
import time
from pathlib import Path

NAME = "duckdb"

# Each version measured, with its minor release's date. Add new ones as they come out.
VERSIONS = {
    "1.2.2": "2025-02-05",
    "1.3.2": "2025-05-21",
    "1.4.5": "2025-09-16",
    "1.5.6": "2026-03-09",
    "2.0.1": "2026-10-21",
}

FILE = Path(".cache/run/duckdb.db").absolute()  # deleted when a session starts and stops
WAL = FILE.with_suffix(".db.wal")


class Session:
    def __init__(self, version: str):
        # A fresh database, and a worker on the version measured to open it.
        for path in (FILE, WAL):
            path.unlink(missing_ok=True)
        FILE.parent.mkdir(parents=True, exist_ok=True)
        self.worker = subprocess.Popen([str(virtualenv(version)), "-m", "dbs.worker_duckdb", str(FILE)],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            loaded = self.call("version")
            if loaded.lstrip("v") != version:
                raise RuntimeError(f"loaded DuckDB {loaded}, not {version}")
        except Exception:
            self.worker.kill()  # no session to stop, so the worker goes now
            self.worker.wait()
            raise

    def call(self, command: str, sql: str = ""):
        """Sends the worker a command, as a line of JSON, and returns its answer, read the same way."""
        self.worker.stdin.write(json.dumps({"command": command, "sql": sql}) + "\n")
        self.worker.stdin.flush()
        answer = json.loads(self.worker.stdout.readline() or '{"error": "the worker exited"}')
        if "error" in answer:
            raise RuntimeError(answer["error"])
        return answer["result"]

    def ingest(self, schema: str, dataset, csv, npz) -> None:
        """Creates the table with schema, then copies the CSV into it."""
        self.execute(schema)
        self.execute(f"COPY {dataset.TABLE} FROM '{csv}' (HEADER)")
        # Moves the data from the WAL into the database file, as DuckDB would soon do on its own.
        self.execute("CHECKPOINT")

    def execute(self, sql: str) -> None:
        self.call("execute", sql)

    def query(self, sql: str) -> tuple[float, int]:
        """The seconds until the worker has fetched sql's last row and said so, and how many rows it had."""
        started = time.perf_counter()
        rows = self.call("query", sql)
        return time.perf_counter() - started, rows

    def size(self, dataset) -> int:
        """The database file's bytes, with any WAL not yet moved into it."""
        return sum(path.stat().st_size for path in (FILE, WAL) if path.exists())

    def stop(self) -> None:
        self.worker.stdin.close()  # the worker's loop ends with its input
        self.worker.wait(timeout=60)
        for path in (FILE, WAL):
            path.unlink(missing_ok=True)


def virtualenv(version: str) -> Path:
    """The Python of a virtualenv with that version of DuckDB, made the first time it's needed."""
    folder = Path(f".cache/venvs/duckdb-{version}")
    python = folder / "bin" / "python"
    if not (folder / ".installed").exists():
        print(f"  installing DuckDB {version}")
        subprocess.run([sys.executable, "-m", "venv", "--clear", str(folder)], check=True)
        # Wheels only: building DuckDB from source would take an hour.
        subprocess.run([str(python), "-m", "pip", "install", "-q", "--only-binary=:all:", f"duckdb=={version}"],
                       check=True)
        (folder / ".installed").touch()
    return python
