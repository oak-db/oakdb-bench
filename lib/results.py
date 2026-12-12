"""Results, one JSON file per workload run on a database version: results/<machine>/<db>-<version>-<workload>.json."""

import json
from pathlib import Path


def path(machine: str, db: str, version: str, workload: str) -> Path:
    return Path("results") / machine / f"{db}-{version}-{workload}.json"


def write(file: Path, result: dict) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(result, indent=1) + "\n")


def all_in(machine: str) -> list[dict]:
    return [json.loads(file.read_text()) for file in sorted((Path("results") / machine).glob("*.json"))]
