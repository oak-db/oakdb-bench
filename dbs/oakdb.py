"""OakDB, from its release image, with a SeaweedFS next to it as its S3. It's driven over gRPC."""

import importlib
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from lib import docker

NAME = "oakdb"

# Each version measured, with its release date. Add new ones as they come out.
VERSIONS = {
    # 0.1.0 is left out, as it can't key a table by two columns.
    "0.1.1": "2026-12-11",
}

SEAWEEDFS = "chrislusf/seaweedfs:4.47"
BUCKET = "bench"
BATCH_ROWS = 50_000  # rows per DirectInsert, keeping it under gRPC's 4 MB message limit
FLUSH_ROWS = 2_000_000  # rows between flushes during an ingest, as the memtable must fit in memory
CLIENTS = os.cpu_count()  # batches sent at once: the engine inserts each on its own thread

# How DirectInsert sends each column type: its ColumnType, and the Column field and message for its values.
TYPES = {
    "text": ("TEXT", "strings", "StringColumn"),
    "time_ms": ("TIME", "u64s", "U64Column"),
    "u32": ("U32", "u32s", "U32Column"),
    "i32": ("I32", "i32s", "I32Column"),
    "f64": ("F64", "f64s", "F64Column"),
}


class Session:
    def __init__(self, version: str):
        import grpc

        self.api, service = protocol()
        image = f"ghcr.io/oak-db/oakdb:{version}"
        docker.pull(SEAWEEDFS)
        docker.pull(image)

        # SeaweedFS first, with its volumes kept to 1 GB, as in OakDB's dev stack, instead of 30 GB.
        self.seaweedfs = docker.run("seaweedfs", SEAWEEDFS, "server", "-dir=/data", "-s3", "-s3.port=8333",
                                    "-master.volumeSizeLimitMB=1024", publish=8333)
        self.s3 = f"http://127.0.0.1:{docker.port(self.seaweedfs, 8333)}/{BUCKET}"
        docker.wait(self.create_bucket, "SeaweedFS")

        # Then the engine, reaching SeaweedFS by its container's name.
        self.engine = docker.run(
            NAME, image, "--s3-endpoint", f"http://{self.seaweedfs}:8333", "--s3-bucket", BUCKET,
            publish=7878,
            # SeaweedFS doesn't check credentials, but the engine needs some.
            env={"AWS_ACCESS_KEY_ID": "any", "AWS_SECRET_ACCESS_KEY": "any", "AWS_REGION": "us-east-1"})
        channel = grpc.insecure_channel(f"127.0.0.1:{docker.port(self.engine, 7878)}",
                                        options=[("grpc.max_receive_message_length", 64 << 20)])
        self.client = service.EngineServiceStub(channel)
        docker.wait(lambda: self.execute("SHOW TABLES;"), "OakDB")

    def create_bucket(self) -> None:
        try:
            urllib.request.urlopen(urllib.request.Request(self.s3, method="PUT"), timeout=5)
        except urllib.error.HTTPError as e:
            if e.code != 409:  # 409: it exists already
                raise

    def ingest(self, schema: str, dataset, csv, npz) -> None:
        """Creates the table with schema, then sends the data with DirectInsert, CLIENTS batches at
        a time, flushing every FLUSH_ROWS rows and at the end, so all of it is in S3."""
        self.execute(schema)
        columns = dataset.columns(npz)
        types = self.api.Schema(columns=[self.column_type(name, kind) for name, kind in dataset.COLUMNS])
        rows = len(columns["ts"])

        def send(start: int) -> None:
            end = min(start + BATCH_ROWS, rows)
            batch = self.api.Batch(columns=[self.column(kind, columns[name][start:end])
                                            for name, kind in dataset.COLUMNS])
            response = self.client.DirectInsert(self.api.DirectInsertRequest(
                table=dataset.TABLE, rows=self.api.RowSet(schema=types, batch=batch)))
            if response.HasField("error"):
                raise RuntimeError(response.error.message)

        with ThreadPoolExecutor(CLIENTS) as clients:
            for flush_start in range(0, rows, FLUSH_ROWS):
                # The stretch's batches all at once, then a flush once they're all in.
                list(clients.map(send, range(flush_start, min(flush_start + FLUSH_ROWS, rows), BATCH_ROWS)))
                self.execute(f"FLUSH {dataset.TABLE};")

    def column_type(self, name: str, kind: str):
        column_type = getattr(self.api, f"COLUMN_TYPE_{TYPES[kind][0]}")
        if kind == "time_ms":
            return self.api.ColumnSchema(name=name, type=column_type, time_unit=self.api.TIME_UNIT_MILLISECONDS)
        return self.api.ColumnSchema(name=name, type=column_type)

    def column(self, kind: str, values):
        _, field, message = TYPES[kind]
        return self.api.Column(**{field: getattr(self.api, message)(values=values.tolist())})

    def execute(self, sql: str):
        response = self.client.ExecuteStatement(self.api.ExecuteStatementRequest(statement=sql))
        if response.HasField("error"):
            raise RuntimeError(response.error.message)
        return response.result

    def query(self, sql: str) -> tuple[float, int]:
        """The seconds until the last row of sql's result arrives, and how many rows it had: the
        result comes in batches, and the last message has the statistics."""
        started = time.perf_counter()
        response = None
        for response in self.client.ExecuteStatementStreaming(self.api.ExecuteStatementStreamingRequest(statement=sql)):
            if response.HasField("error"):
                raise RuntimeError(response.error.message)
        if response is None:
            raise RuntimeError("the engine sent no result")
        return time.perf_counter() - started, response.result.statistics.rows_returned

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
        docker.remove(self.engine)
        docker.remove(self.seaweedfs)


def protocol():
    """The engine's gRPC messages and client, generated from engine.proto on master the first time.
    Every version uses master's, as the protocol only grows."""
    folder = Path(".cache/proto")
    proto = folder / "engine" / "v1" / "engine.proto"
    if not (proto.parent / "engine_pb2_grpc.py").exists():
        proto.parent.mkdir(parents=True, exist_ok=True)
        url = "https://raw.githubusercontent.com/oak-db/oakdb/master/api/proto/engine/v1/engine.proto"
        proto.write_bytes(urllib.request.urlopen(url, timeout=30).read())
        subprocess.run([sys.executable, "-m", "grpc_tools.protoc", f"-I{folder}", f"--python_out={folder}",
                        f"--grpc_python_out={folder}", str(proto)], check=True)
    if str(folder.absolute()) not in sys.path:
        sys.path.insert(0, str(folder.absolute()))  # the generated client imports engine.v1.engine_pb2
    return importlib.import_module("engine.v1.engine_pb2"), importlib.import_module("engine.v1.engine_pb2_grpc")
