"""Repeat inspection and camera rendering from trusted local run directories."""

import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image

from arc.runtime.artifacts import manifest
from arc.sim.record import Replay
from arc.sim.render import Renderer
from arc.sim.server import write_json

from .experiment import assess
from .task import load_task, task_dirs


def digest(folder: Path):
    paths = [
        folder / "process.json",
        folder / "input.json",
        folder / "score.json",
        folder / "world" / "events.jsonl",
    ]
    for optional in ("telemetry.json", "activity.jsonl"):
        if (path := folder / "world" / optional).exists():
            paths.append(path)
    for scene in sorted((folder / "world").glob("scene-*")):
        paths.extend(scene / name for name in ("model.zip", "states.f64", "manifest.json"))
    result = {}
    for file in paths:
        with file.open("rb") as f:
            result[str(file.relative_to(folder))] = hashlib.file_digest(f, "sha256").hexdigest()
    return result


def seal(folder):
    write_json(folder / "checksums.json", digest(folder))


def check_handoff(root: Path, session: dict, task, folders: list[Path], result: dict):
    """Match the inspected trials to the program and installation saved at handoff."""
    handoff = json.loads((root / "handoff.json").read_text())
    production = json.loads((root / "production.json").read_text())
    if manifest(root / "delivery") != handoff["files"] or "program/main.py" not in handoff["files"]:
        raise ValueError("Delivered program or report changed")
    layout = handoff["layout"]
    if station := handoff.get("station"):
        if manifest(root / "installed") != station["files"]:
            raise ValueError("Installed station source changed")
        xml = layout.get("blueprint")
        digest = hashlib.sha256(xml.encode()).hexdigest() if xml is not None else None
        if digest != station.get("model_sha256"):
            raise ValueError("Installed equipment differs from handoff")
    if session["mode"] == "run":
        spec = json.loads((root / "commissioning.json").read_text())
        services = json.loads((root / "services.json").read_text())
        if spec["images"] != production["images"] or spec["trials"] != len(folders):
            raise ValueError("Production differs from commissioning contract")
        if handoff["services"] != services or services["totals"] != result["service"]:
            raise ValueError("Service receipts differ from handoff")
    if production["trials"] != len(folders):
        raise ValueError("Incorrect number of production jobs")
    for i, folder in enumerate(folders):
        actual = json.loads((folder / "input.json").read_text())
        expected = {
            "task": task.slug if task.root in task_dirs() else "/task",
            "options": task.options,
            "layout": layout,
            "development": False,
            "seed": production["seed"] + i,
        }
        if actual != expected:
            raise ValueError(f"{folder.name} input differs from production plan")


def verify(root: Path, task_dir: Path | None = None):
    session = json.loads((root / "session.json").read_text())
    if not task_dir and session["task"] not in {d.name for d in task_dirs()}:
        raise ValueError("Please specify --task-dir with the trusted task definition")
    task = load_task(task_dir or session["task"], session["options"])
    if (task.slug, task.version, task.timeout, task.observe) != (
        session["task"],
        session["version"],
        session["timeout_s"],
        session["observe_s"],
    ):
        raise ValueError("Task or version mismatch")
    if not (root / "result.json").is_file():
        raise ValueError("No completed evaluation in this run")
    result = json.loads((root / "result.json").read_text())
    count = len(list(root.glob("trial-*")))
    if not count and session["mode"] == "run" and not (root / "handoff.json").exists():
        raise ValueError("No handoff. There are no production jobs to verify. See result.json.")
    folders = [root / f"trial-{i:03d}" for i in range(1, count + 1)]
    if not count or count != result["trials"] or not all(f.is_dir() for f in folders):
        raise ValueError("Missing or unexpected trials")
    if session["mode"] in {"run", "evaluate"}:
        check_handoff(root, session, task, folders, result)
    elif session["mode"] != "demo" or len(folders) != 1:
        raise ValueError("Unexpected evaluation mode or trial count")
    accepted = 0
    for folder in folders:
        saved = json.loads((folder / "checksums.json").read_text())
        if digest(folder) != saved:
            raise ValueError(f"{folder.name} evidence checksum mismatch")
        outcome = json.loads((folder / "process.json").read_text())
        repeat = assess(task, folder, outcome)
        if repeat != json.loads((folder / "score.json").read_text()):
            raise ValueError(f"{folder.name} inspection mismatch")
        print(f"{folder.name}  verified  {'PASS' if repeat['passed'] else 'FAIL'}")
        accepted += repeat["passed"]
    if accepted != result["accepted"] or (accepted == len(folders)) != result["passed"]:
        raise ValueError("Aggregate verdict mismatch")
    return True


def exposure(root, clip, camera, second, output):
    if clip not in {"development", *(p.name for p in root.glob("trial-*"))}:
        raise ValueError("Unknown recording")
    if second is not None and (not np.isfinite(second) or second < 0):
        raise ValueError("Specify a nonnegative, finite time")
    scenes = sorted((root / clip / "world").glob("scene-*"))
    if not scenes:
        raise ValueError("No recorded states")
    # Pick the installation in force at the requested instant, then its closest exposure.
    for scene in reversed(scenes):
        log = Replay(scene)
        if second is None or log.states[0, 0] <= second:
            break
    if camera not in log.cameras:
        raise ValueError(f"Camera not present in {scene.name}")
    index = (
        len(log.states) - 1 if second is None else int(np.argmin(abs(log.states[:, 0] - second)))
    )
    renderer = Renderer(log.model)
    try:
        # MuJoCo keeps rendering state across camera calls. Recreate the predecessor
        # of this view in the live worker's ordered camera cycle before reading pixels.
        cameras = list(log.cameras)
        position = cameras.index(camera)
        if position or index:
            previous = log.seek(index if position else index - 1)
            renderer.frame(previous, **log.cameras[cameras[position - 1]])
        state = log.seek(index)
        rgb, depth = renderer.frame(state, **log.cameras[camera])
    finally:
        renderer.close()
    output.mkdir(parents=True, exist_ok=False)
    Image.fromarray(rgb).save(output / "rgb.png")
    np.save(output / "depth.npy", depth, allow_pickle=False)
    meta = {
        "clip": clip,
        "scene": scene.name,
        "sequence": index,
        "camera": camera,
        "timestamp": state.time,
        "depth": "optical axis, metres",
    }
    write_json(output / "frame.json", meta)
    print(json.dumps(meta))
