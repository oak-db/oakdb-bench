<p align="center">
  <img src="assets/logo.svg#gh-light-mode-only" alt="OakDB" width="140" />
  <img src="assets/logo-dark.svg#gh-dark-mode-only" alt="OakDB" width="140" />
</p>

<h1 align="center">OakDB Bench</h1>

<p align="center">
  <strong>OakDB against other databases, release by release.</strong><br />
  The same data and the same questions for every database, on the same machine.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/status-experimental-orange" alt="Status: experimental" />
  <a href="https://www.python.org"><img src="https://img.shields.io/badge/python-3.11%2B-blue?logo=python" alt="Python 3.11+" /></a>
  <a href="https://www.docker.com"><img src="https://img.shields.io/badge/docker-required-blue?logo=docker" alt="Docker required" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="License: MIT" /></a>
</p>

<p align="center">
  <a href="#what-it-measures">What it measures</a> |
  <a href="#run-it">Run it</a> |
  <a href="#add-a-version">Add a version</a> |
  <a href="#add-a-dataset-a-workload-or-a-database">Add a dataset, a workload or a database</a>
</p>

---

OakDB Bench runs workloads on multiple versions of each database, captures their key performance metrics, and plots them by release date. It's how [OakDB](https://github.com/oak-db/oakdb) tracks its regressions and speedups, and how it compares with the databases around it.

> The benchmark is at an early stage. Its workloads and databases will grow.

## What it measures

It runs OakDB, PostgreSQL and DuckDB. Each workload ingests as many rows as it needs of one or more datasets, generated from a fixed seed so every run gets the same rows.

There's only one dataset so far, `sensors`: 10,000 IoT devices reporting over one week, keyed by `(device, ts)`. Two workloads run on it:

- `basic`, on 100k rows: ingest, then lookups and simple aggregates.
- `analytics`, on 10M rows: ingest, then heavy expressions and statistics over the whole table, such as the heat index (how hot it feels to a human, by the standard formula), the dew point (the temperature at which dew would form), anomaly filters (readings that look wrong, by several rules at once), correlations and quantiles.

Each workload runs 3 times, each on a fresh instance. The plots show each workload's queries together, its ingest time and storage, and a headline comparing each database's newest version. Ingest is timed until the data is durable, including the client's part: reading the CSV for `COPY`, or OakDB's Python client converting the rows for its `insert`. It uses every core: DuckDB's `COPY` does so on its own, PostgreSQL runs a `COPY` per core on its own slice of the CSV, and OakDB gets an `insert` per core at once. It also records the amount of bytes stored after it. Any other statement, such as `ANALYZE`, is timed until it's done.

Each database is set up the way its users would set it up. Nothing is tuned to win a workload at the cost of everything else, such as turning off durability for faster ingest.

## Run it

It needs Linux, Docker and Python 3.11 or later. The first run makes a virtualenv in `.venv`.

```sh
./bench [plot]
```

It runs every workload on every listed version of every database, skipping the ones that already have results, then draws the plots. With `plot`, it only draws the plots. To run a workload again, delete its results file, `results/<machine>/<database>-<version>-<workload>.json`.

Results are kept as JSON in `results/<machine>/`, one file per workload run on a version, and the plots, as SVGs, in `plots/<machine>/`. Both are committed: the results so the next run starts from them, and the plots so they can be browsed here, in [`plots/`](plots/).


## Add a version

Each database lists the versions it measures in `VERSIONS`, at the top of `dbs/<name>.py`, each with its release date. When a version comes out, add it there and run `./bench`:

```python
VERSIONS = {
    "18.7": "2025-09-25",
    "19.0": "2026-11-16",
}
```


## Add a dataset, a workload or a database

- A dataset is a file in `datasets/` that generates rows. See `datasets/sensors.py`.
- A workload is a folder in `workloads/` with one script per database, listing its steps in order. See `workloads/basic/`, and add the folder to `WORKLOADS` in `bench.py`.
- A database is a file in `dbs/` that lists its versions and knows how to start it, ingest into it and query it. See `dbs/postgres.py`, and add it to `DATABASES` in `bench.py`.
