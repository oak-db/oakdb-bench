"""Starting and stopping the containers the databases run in."""

import subprocess
import time

NETWORK = "oakbench"  # every container joins it, so they can reach each other by name


def sh(*command: str, check: bool = True) -> str:
    """Runs a command, returning what it printed."""
    result = subprocess.run(command, capture_output=True, text=True)
    if check and result.returncode != 0:
        raise RuntimeError(f"{' '.join(command)} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def pull(image: str) -> None:
    """Pulls an image, unless it's here already."""
    if not sh("docker", "image", "ls", "-q", image):
        print(f"  pulling {image}")
        sh("docker", "pull", "-q", image)


def run(name: str, image: str, *args: str, publish: int, env: dict[str, str] = {},
        options: tuple[str, ...] = ()) -> str:
    """Starts a container named oakbench-<name>, replacing any left from an earlier run, and returns
    its name. Its port publish is reachable from this machine, on a port Docker picks (see port)."""
    name = f"oakbench-{name}"
    remove(name)
    sh("docker", "network", "create", NETWORK, check=False)  # fails if it exists already, which is fine
    environment = [arg for key, value in env.items() for arg in ("-e", f"{key}={value}")]
    sh("docker", "run", "-d", "--name", name, "--network", NETWORK, "-p", f"127.0.0.1::{publish}",
       *environment, *options, image, *args)
    return name


def port(name: str, published: int) -> int:
    """The port on this machine that reaches a container's published port."""
    return int(sh("docker", "port", name, str(published)).splitlines()[0].rsplit(":", 1)[1])


def remove(name: str) -> None:
    """Removes a container and its data, if it exists."""
    sh("docker", "rm", "-f", "-v", name, check=False)


def remove_all() -> None:
    """Removes every container the bench started."""
    for name in sh("docker", "ps", "-a", "--format", "{{.Names}}", "--filter", "name=^oakbench-").split():
        remove(name)


def wait(ready, what: str, timeout: float = 120) -> None:
    """Calls ready() every half second until it stops raising."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            ready()
            return
        except Exception as error:
            if time.monotonic() > deadline:
                raise RuntimeError(f"{what} wasn't ready after {timeout:.0f}s") from error
        time.sleep(0.5)
