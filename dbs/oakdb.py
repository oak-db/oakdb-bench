"""OakDB, from its release image, with a SeaweedFS next to it as its S3. It's driven by its
Python client, oakdb-client."""

import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import oakdb

from lib import docker
from lib.machine import describe

NAME = "oakdb"

# Each version measured, with its release date. Add new ones as they come out.
VERSIONS = {
    # 0.1.0 is left out, as it can't key a table by two columns.
    "0.1.1": "2026-12-11",
    "0.1.2": "2026-12-19",
    "0.1.3": "2026-12-20",
}

SEAWEEDFS = "chrislusf/seaweedfs:4.47"
BUCKET = "bench"
FLUSH_ROWS = 2_000_000  # rows between flushes during an ingest, as the memtable must fit in memory
CLIENTS = os.cpu_count()  # inserts sent at once: the engine runs each on its own thread


class Session:
    def __init__(self, version: str):
        image = f"ghcr.io/oak-db/oakdb:{version}"
        docker.pull(SEAWEEDFS)
        docker.pull(image)

        # SeaweedFS first, with its volumes kept to 1 GB, as in OakDB's dev stack, instead of 30 GB.
        self.seaweedfs = docker.run("seaweedfs", SEAWEEDFS, "server", "-dir=/data", "-s3", "-s3.port=8333",
                                    "-master.volumeSizeLimitMB=1024", publish=8333)
        self.s3 = f"http://127.0.0.1:{docker.port(self.seaweedfs, 8333)}/{BUCKET}"
        docker.wait(self.create_bucket, "SeaweedFS")

        # As much cache as PostgreSQL gets. 0.1.1 had none.
        cache = () if version == "0.1.1" else ("--cache-size", f"{max(1, describe()['ram_gb'] // 4)}GB")

        # Then the engine, reaching SeaweedFS by its container's name.
        # 0.1.3 named the bucket with --storage, and wrote DELTA as CODEC(DELTA).
        self.old = version in ("0.1.1", "0.1.2")
        storage = ("--s3-bucket", BUCKET) if self.old else ("--storage", f"s3://{BUCKET}")
        self.engine = docker.run(
            NAME, image, "--s3-endpoint", f"http://{self.seaweedfs}:8333", *storage,
            *cache, publish=7878,
            # SeaweedFS doesn't check credentials, but the engine needs some.
            env={"AWS_ACCESS_KEY_ID": "any", "AWS_SECRET_ACCESS_KEY": "any", "AWS_REGION": "us-east-1"})
        self.client = oakdb.connect(f"127.0.0.1:{docker.port(self.engine, 7878)}")
        docker.wait(lambda: self.execute("SHOW TABLES;"), "OakDB")

    def create_bucket(self) -> None:
        try:
            urllib.request.urlopen(urllib.request.Request(self.s3, method="PUT"), timeout=5)
        except urllib.error.HTTPError as e:
            if e.code != 409:  # 409: it exists already
                raise

    def ingest(self, schema: str, dataset, csv, npz) -> None:
        """Creates the table with schema, then inserts the data, flushing every FLUSH_ROWS rows and
        at the end, so all of it is in S3. Each stretch is split among CLIENTS inserts at once.
        From 0.1.3 the table isn't compressed, as nothing in schema asks for it."""
        self.execute(schema if self.old else schema.replace(" DELTA", " CODEC(DELTA)"))
        columns = dataset.columns(npz)
        rows = len(columns["ts"])

        def insert(part: tuple[int, int]) -> None:
            start, end = part
            self.client.insert(dataset.TABLE, {name: columns[name][start:end] for name, _ in dataset.COLUMNS})

        with ThreadPoolExecutor(CLIENTS) as clients:
            for stretch in range(0, rows, FLUSH_ROWS):
                end = min(stretch + FLUSH_ROWS, rows)
                step = -(-(end - stretch) // CLIENTS)  # rows per insert, rounded up
                list(clients.map(insert, [(a, min(a + step, end)) for a in range(stretch, end, step)]))
                self.execute(f"FLUSH {dataset.TABLE};")

    def execute(self, sql: str):
        return self.client.execute(sql)

    def query(self, sql: str) -> tuple[float, int]:
        """The seconds until sql's whole result is in, and how many rows it had."""
        started = time.perf_counter()
        result = self.client.query(sql)
        return time.perf_counter() - started, result.rows_returned

    def size(self, dataset) -> int:
        """The bytes of every object in the bucket, from S3's listing, a page of up to 1,000 at a time."""
        total, token = 0, ""
        while True:
            url = f"{self.s3}?list-type=2" + (f"&continuation-token={urllib.parse.quote(token)}" if token else "")
            page = urllib.request.urlopen(url, timeout=30).read().decode()
            total += sum(int(size) for size in re.findall(r"<Size>(\d+)</Size>", page))
            more = re.search(r"<NextContinuationToken>([^<]+)</NextContinuationToken>", page)
            if not more:
                return total
            token = more[1]

    def stop(self) -> None:
        self.client.close()
        docker.remove(self.engine)
        docker.remove(self.seaweedfs)

