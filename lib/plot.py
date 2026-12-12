"""Draws the plots, as SVGs in plots/<machine>/. Lower is better in all of them."""

import datetime
import math
import shutil
import statistics
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # draws to files, with no window
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

from lib import results  # noqa: E402

# Each database's name and color, the same in every plot.
DATABASES = {
    "oakdb": ("OakDB", "#257de0"),
    "postgres": ("PostgreSQL", "#f47230"),
    "duckdb": ("DuckDB", "#00b894"),
}
# Soft greys instead of black, so the data stands out.
plt.rcParams.update({
    "font.size": 9, "text.color": "#333333", "axes.labelcolor": "#555555", "axes.titlecolor": "#333333",
    "axes.edgecolor": "#cccccc", "xtick.color": "#777777", "ytick.color": "#777777",
    "xtick.major.size": 0, "ytick.major.size": 0, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": "#f0f0f0", "axes.axisbelow": True,
    "lines.linewidth": 2, "lines.solid_capstyle": "round", "svg.fonttype": "none",
})


def draw(machine: str) -> Path:
    """Draws the plots from a machine's results, and returns the folder they're in."""
    out = Path("plots") / machine
    shutil.rmtree(out, ignore_errors=True)  # drawn anew from the results
    out.mkdir(parents=True)

    by_workload: dict[str, list[dict]] = {}
    for result in results.all_in(machine):
        by_workload.setdefault(result["workload"], []).append(result)

    headline = {}
    for workload, found in by_workload.items():
        headline[workload] = draw_workload(out, workload, found)
    headline = {workload: times for workload, times in headline.items() if times}
    if headline:
        draw_headline(out / "headline.svg", headline)
    return out


def draw_workload(out: Path, workload: str, found: list[dict]) -> dict[str, float]:
    """Draws a workload's query time, and its ingest time and storage if its ingest is measured.
    Returns each database's query time on its newest version, for the headline."""
    ingest_times, storage = points(found, ingest_seconds), points(found, storage_mib)
    if ingest_times:
        draw_lines(out / f"{workload}-ingest.svg", f"Ingest time, {workload} workload", "Time (s)", ingest_times)
    if storage:
        draw_lines(out / f"{workload}-storage.svg", f"Storage, {workload} workload", "Size (MiB)", storage)

    # The queries together: the geometric mean of the queries every version answered, so the
    # points compare. A version that answered none, as when its ingest failed, is left out.
    answered = {id(result): {name for name, step in result["steps"].items()
                             if step["kind"] == "query" and "seconds" in step} for result in found}
    left_out = [result for result in found if not answered[id(result)]]
    for result in left_out:
        print(f"  {workload}: {result['db']} {result['version']} answered no query, so it's left out")
    found = [result for result in found if answered[id(result)]]
    if not found:
        return {}
    common = set.intersection(*(answered[id(result)] for result in found))
    for name in sorted(set.union(*(answered[id(result)] for result in found)) - common):
        print(f"  {workload}: {name} failed on some version, so it's left out of the queries plot")
    if not common:
        return {}

    def query_time(steps: dict) -> float:
        return geomean(statistics.mean(steps[name]["seconds"]) for name in common) * 1000

    draw_lines(out / f"{workload}-queries.svg", f"All {len(common)} queries, {workload} workload",
               "Time (ms)", points(found, query_time))

    # For the headline: each database's newest version.
    newest = {result["db"]: result for result in sorted(found, key=lambda result: result["release_date"])}
    return {db: query_time(result["steps"]) for db, result in newest.items()}


def measured_ingest(steps: dict) -> dict:
    """The workload's ingest step, if it's measured and didn't fail."""
    return next((step for step in steps.values() if step["kind"] == "ingest" and "size_bytes" in step), {})


def ingest_seconds(steps: dict) -> float | None:
    ingest = measured_ingest(steps)
    return statistics.mean(ingest["seconds"]) if ingest else None


def storage_mib(steps: dict) -> float | None:
    ingest = measured_ingest(steps)
    return ingest["size_bytes"] / 1024**2 if ingest else None


def points(found: list[dict], value) -> dict[str, list[tuple[str, str, float]]]:
    """Each database's points: a release date, a version, and value(steps), for each result that has one."""
    series: dict[str, list] = {}
    for result in found:
        if (y := value(result["steps"])) is not None:
            series.setdefault(result["db"], []).append((result["release_date"], result["version"], y))
    return series


def geomean(values) -> float:
    values = list(values)
    return math.exp(sum(math.log(v) for v in values) / len(values))


def readable(name: str) -> str:
    """A name in words, as one_device_day to "One device day"."""
    return name.replace("_", " ").capitalize()


def draw_lines(path: Path, title: str, ylabel: str, series: dict[str, list]) -> None:
    """A line per database through its versions, at their release dates, each point labeled with its version."""
    fig, ax = plt.subplots(figsize=(7, 4))
    for db in (db for db in DATABASES if db in series):
        name, color = DATABASES[db]
        found = sorted(series[db])
        dates = [datetime.date.fromisoformat(date) for date, _, _ in found]
        values = [value for _, _, value in found]
        ax.plot(dates, values, color=color, marker="o", markersize=5, markeredgecolor="white", label=name)
        for date, (_, version, value) in zip(dates, found):
            ax.annotate(version, (date, value), xytext=(0, 6), textcoords="offset points",
                        ha="center", fontsize=7, color="#888888")
    ax.set_ylim(bottom=0)  # from zero, so the gaps look as big as they are
    ax.margins(x=0.08)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    ax.set_title(title)
    ax.set_xlabel("Release date")
    ax.set_ylabel(ylabel)
    ax.legend(frameon=False)
    fig.autofmt_xdate()
    save(fig, path)


def draw_headline(path: Path, headline: dict[str, dict[str, float]]) -> None:
    """One panel per workload, with a bar per database: its newest version's query time, as
    times slower than the fastest."""
    fig, panels = plt.subplots(1, len(headline), figsize=(max(7, 3.5 * len(headline)), 3), squeeze=False)
    for ax, (workload, times) in zip(panels[0], headline.items()):
        dbs = [db for db in DATABASES if db in times][::-1]  # the first database on top
        slower = [times[db] / min(times.values()) for db in dbs]
        ax.barh([DATABASES[db][0] for db in dbs], slower, color=[DATABASES[db][1] for db in dbs], height=0.6)
        for y, x in enumerate(slower):
            ax.annotate(f"{x:.1f}×", (x, y), xytext=(4, 0), textcoords="offset points", va="center", color="#555555")
        ax.set_xlim(0, max(slower) * 1.2)  # room for the labels
        ax.grid(axis="y", visible=False)
        ax.set_title(f"{readable(workload)} workload")
        ax.set_xlabel("Times slower than the fastest")
    fig.suptitle("Newest versions compared")
    save(fig, path)


def save(fig, path: Path) -> None:
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
