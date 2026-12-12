"""Runs each workload on each database version that has no results for it yet, then draws the plots.

    ./bench          run what has no results, then draw the plots
    ./bench plot     only draw the plots

To run a workload again, delete its results file.
"""

import importlib
import os
import sys
import time
from pathlib import Path

os.chdir(Path(__file__).parent)

from dbs import duckdb, oakdb, postgres  # noqa: E402
from lib import docker, machine, plot, results  # noqa: E402

DATABASES = [oakdb, postgres, duckdb]
WORKLOADS = ["basic", "analytics"]  # folders in workloads/
RUNS = 3  # each workload runs this many times, each on a fresh instance
DATA = Path(".cache/data")


def run_workload(db, version: str, date: str, workload: str, this_machine: dict) -> None:
    """Runs a workload on one version of a database, unless it has results already, and saves them."""
    file = results.path(machine.slug(this_machine), db.NAME, version, workload)
    if file.exists() or not Path(f"workloads/{workload}/{db.NAME}.py").exists():
        return
    steps = importlib.import_module(f"workloads.{workload}.{db.NAME}").STEPS

    runs = []
    try:
        for i in range(RUNS):
            print(f"{db.NAME} {version}, {workload}: run {i + 1} of {RUNS}")
            session = db.Session(version)
            try:
                runs.append(run_steps(session, steps))
            finally:
                session.stop()
    except Exception as e:
        # A database that won't start skips this workload, and the run goes on with the next.
        print(f"  failed: {e}")
        docker.remove_all()  # anything it started before failing
        return

    results.write(file, {
        "db": db.NAME, 
        "version": version, 
        "release_date": date, 
        "workload": workload,
        "machine": this_machine, 
        "steps": combine(runs),
    })


def run_steps(session, steps: list) -> dict:
    """Runs the steps in order, returning the metrics of the measured ones, and of any that failed."""
    metrics = {}
    for step in steps:
        try:
            measured = {"kind": step.kind, **run_step(session, step)}
            if step.measured:
                print(f"    {step.name:<36} {measured['seconds'] * 1000:12.1f} ms")
                metrics[step.name] = measured
        except Exception as e:
            print(f"    {step.name:<36} failed: {e}")
            metrics[step.name] = {"kind": step.kind, "error": str(e)}
    return metrics


def run_step(session, step) -> dict:
    """Runs one step, returning its seconds, and what else its kind measures."""
    if step.kind == "query":
        seconds, rows = session.query(step.sql)  # timed by the session, until its last row arrives
        return {"seconds": seconds, "rows": rows}

    if step.kind == "statement":
        started = time.perf_counter()
        session.execute(step.sql)
        return {"seconds": time.perf_counter() - started}

    csv, npz = data_files(step.data, step.rows)  # before the clock starts
    started = time.perf_counter()
    session.ingest(step.sql, step.data, csv, npz)
    metrics = {"seconds": time.perf_counter() - started, "rows": step.rows}
    if step.measured:
        metrics["size_bytes"] = session.size(step.data)
    return metrics


def combine(runs: list[dict]) -> dict:
    """Each step's metrics from the last run, with its seconds from every run, in a list.
    A step that failed in any run keeps that failure."""
    combined = {}
    for name in dict.fromkeys(name for run in runs for name in run):
        recorded = [run[name] for run in runs if name in run]
        failures = [metrics for metrics in recorded if "error" in metrics]
        if failures:
            combined[name] = failures[0]
        else:
            combined[name] = {**recorded[-1], "seconds": [metrics["seconds"] for metrics in recorded]}
    return combined


def data_files(data, rows: int) -> tuple[Path, Path]:
    """The CSV and NumPy files of a dataset with that many rows, generated the first time they're needed."""
    name = f"{data.__name__.split('.')[-1]}-{rows}"
    csv, npz = (DATA / f"{name}.csv").absolute(), (DATA / f"{name}.npz").absolute()
    if not csv.exists():
        print(f"generating {name}")
        DATA.mkdir(parents=True, exist_ok=True)
        # Written under another name, then renamed, so a generation cut short is never used.
        partial = csv.with_suffix(".partial")
        data.generate(rows, partial, npz)
        partial.rename(csv)
    return csv, npz


def main() -> None:
    this_machine = machine.describe()
    if sys.argv[1:] != ["plot"]:
        for db in DATABASES:
            for version, date in db.VERSIONS.items():
                for workload in WORKLOADS:
                    run_workload(db, version, date, workload, this_machine)
    print(f"plots in {plot.draw(machine.slug(this_machine))}/")


if __name__ == "__main__":
    main()
