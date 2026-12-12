"""PostgreSQL, from its official image, set up for the machine it runs on."""

import os
import time
from concurrent.futures import ThreadPoolExecutor

import psycopg

from lib import docker
from lib.machine import describe

NAME = "postgres"
CLIENTS = os.cpu_count()  # COPY sessions at once, each on its own slice of the CSV, as for a big load

# Each version measured, with its major release's date. Add new ones as they come out.
VERSIONS = {
    "15.20": "2022-10-13",
    "16.16": "2023-09-14",
    "17.12": "2024-09-26",
    "18.7": "2025-09-25",
    "19.0": "2026-11-16",
}


class Session:
    def __init__(self, version: str):
        image = f"postgres:{version}"
        docker.pull(image)

        # What a deployment on this machine would set.
        machine = describe()
        ram, cores = machine["ram_gb"], machine["cores"]
        settings = {
            "shared_buffers": f"{max(1, ram // 4)}GB",  # PostgreSQL's own cache: a quarter of the RAM
            "effective_cache_size": f"{max(1, ram * 3 // 4)}GB",  # what the system caches too, for the planner
            "work_mem": f"{max(64, ram * 8)}MB",  # for each sort or hash in a query
            "max_parallel_workers_per_gather": str(max(2, cores // 2)),  # half the cores per query
            "max_wal_size": "8GB",  # fewer checkpoints while ingesting
        }
        args = [arg for key, value in settings.items() for arg in ("-c", f"{key}={value}")]

        self.container = docker.run(
            NAME, image, *args, publish=5432, env={"POSTGRES_PASSWORD": "bench"},
            # Parallel queries share memory through /dev/shm, which Docker keeps at 64 MB.
            options=("--shm-size", f"{max(1, ram // 8)}g"))
        def ready() -> None:
            self.connection = self.connect()

        docker.wait(ready, "PostgreSQL")

    def connect(self):
        return psycopg.connect(host="127.0.0.1", port=docker.port(self.container, 5432),
                               user="postgres", password="bench", autocommit=True)

    def ingest(self, schema: str, dataset, csv, npz) -> None:
        """Creates the table with schema, then copies the CSV into it with CLIENTS sessions at once,
        each on its own slice of the file."""
        self.connection.execute(schema)

        # Cut the file into CLIENTS slices of whole lines, after the header.
        size = os.path.getsize(csv)
        with open(csv, "rb") as f:
            cuts = [len(f.readline())]
            for i in range(1, CLIENTS):
                f.seek(cuts[0] + (size - cuts[0]) * i // CLIENTS)
                f.readline()  # to the start of the next line
                cuts.append(max(f.tell(), cuts[-1]))
        cuts.append(size)

        def copy(start: int, end: int) -> None:
            with self.connect() as connection, connection.cursor() as cursor, open(csv, "rb") as f, \
                    cursor.copy(f"COPY {dataset.TABLE} FROM STDIN (FORMAT csv)") as copy:
                f.seek(start)
                while start < end:  # a megabyte at a time
                    data = f.read(min(1 << 20, end - start))
                    copy.write(data)
                    start += len(data)

        with ThreadPoolExecutor(CLIENTS) as clients:
            list(clients.map(copy, cuts[:-1], cuts[1:]))

    def execute(self, sql: str) -> None:
        self.connection.execute(sql)

    def query(self, sql: str) -> tuple[float, int]:
        """The seconds until the last row of sql's result arrives, and how many rows it had."""
        with self.connection.cursor() as cursor:
            started = time.perf_counter()
            cursor.execute(sql)
            rows = cursor.fetchall()
            return time.perf_counter() - started, len(rows)

    def size(self, dataset) -> int:
        """The table's bytes on disk, with its indexes."""
        return self.connection.execute("SELECT pg_total_relation_size(%s)", (dataset.TABLE,)).fetchone()[0]

    def stop(self) -> None:
        docker.remove(self.container)
