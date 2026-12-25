"""Entry point shared by local demos and the simulation container."""

import json
import os
import signal
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

if sys.platform.startswith("linux"):
    os.environ.setdefault("MUJOCO_GL", "egl")

from arc.benchmark import load_task
from arc.benchmark.experiment import judge, reference, summarize
from arc.sim.maintenance import Maintenance
from arc.sim.server import Server, write_json


def station(task, path, seed, address, *, layout=None, development=False, cameras=True):
    layout = layout or {}
    return Server(
        task.build(seed, layout),
        address=address,
        log=path / "world",
        cameras=cameras,
        maintenance=Maintenance(task, seed, layout) if development else None,
        task=None if development else task,
    )


def serve(server):
    def stop(*_):
        server.stop = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    server.run()


def demo(task, root: Path, seed: int):
    trial = root / "trial-001"
    trial.mkdir()
    write_json(trial / "input.json", {"seed": seed})
    server = station(task, trial, seed, "tcp://127.0.0.1:*")
    with ThreadPoolExecutor(1) as worker:
        future = worker.submit(server.run)
        try:
            address = server.endpoint.bound.result(timeout=25)
            outcome = reference(task, root, trial, address)
            (trial / "world" / "finish").touch()
            future.result(timeout=task.observe + 15)
        finally:
            server.stop = True
    verdict = judge(task, trial, outcome)
    return summarize(root, [verdict])


def container(root):
    data = json.loads((root / "input.json").read_text())
    task = load_task(data["task"], data["options"])
    serve(
        station(
            task,
            root,
            data["seed"],
            "tcp://0.0.0.0:8000",
            layout=data["layout"],
            development=data["development"],
        )
    )


if __name__ == "__main__":
    container(Path("/results"))
