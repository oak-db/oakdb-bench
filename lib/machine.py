"""The machine a run is on. Results and plots are kept apart per machine, as they only compare on one."""

import os
import re


def describe() -> dict:
    """The CPU's model, its cores and the GBs of RAM."""
    cpu = "unknown cpu"
    with open("/proc/cpuinfo") as f:
        for line in f:
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    with open("/proc/meminfo") as f:
        kib = int(f.readline().split()[1])  # the first line is MemTotal
    return {"cpu": cpu, "cores": os.cpu_count(), "ram_gb": round(kib / 1024**2)}


def slug(machine: dict) -> str:
    """A folder name for the machine, as intel-core-i5-7300hq-4c-8g."""
    cpu = machine["cpu"].lower()
    cpu = re.sub(r"\(r\)|\(tm\)|cpu|processor|@.*|\d+-core", "", cpu)  # trademarks, clock speed, filler
    cpu = re.sub(r"[^a-z0-9]+", "-", cpu).strip("-")
    return f"{cpu}-{machine['cores']}c-{machine['ram_gb']}g"
