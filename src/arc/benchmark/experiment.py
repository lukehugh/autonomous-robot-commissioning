"""One run directory for CLI demos, open-ended development and independent trials."""

import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from arc import __version__
from arc.sim.server import write_json

from .trial import Trial, Verdict


def create(task, mode: str, output: Path | None):
    now = datetime.now(UTC)
    root = output or Path("runs") / f"{now:%Y%m%d-%H%M%S}-{task.slug}-{uuid4().hex[:6]}"
    try:
        root.mkdir(mode=0o700, parents=True, exist_ok=False)
    except FileExistsError as exc:
        raise FileExistsError(
            f"{root} already exists. Choose a new --out directory or omit --out for a unique run."
        ) from exc
    task.brief(root / "job")
    write_json(
        root / "session.json",
        {
            "format": 1,
            "arc": __version__,
            "mode": mode,
            "started": now.isoformat(),
            "task": task.slug,
            "title": task.title,
            "version": task.version,
            "options": task.options,
            "timeout_s": task.timeout,
            "observe_s": task.observe,
        },
    )
    print(f"Run directory  {root}", flush=True)
    return root


def assess(task, folder: Path, outcome: dict):
    """Process health and physical acceptance are both necessary."""
    try:
        trial = Trial(folder / "world")
        physical = task.score(trial)
    except (OSError, ValueError, KeyError, IndexError) as error:
        # Incomplete evidence can never produce a pass.
        checks = {"inspection": False}
        verdict = {"checks": checks, "metrics": {}, "error": str(error)[:500]}
    else:
        # A broken task definition must stop grading, even when the process succeeded.
        if not isinstance(physical, Verdict):
            raise ValueError("Invalid task verdict. Return a Verdict from score(trial).")
        verdict = physical.as_dict()
        checks = verdict["checks"]
        checks["inspection"] = trial.events[-1]["t"] - trial.exit_time >= task.observe - 1e-6
    checks["program"] = outcome["exit"] == 0 and not outcome["timeout"]
    checks["deadline"] = not outcome["timeout"] and outcome["elapsed_s"] <= task.timeout
    verdict["passed"] = all(checks.values())
    verdict["elapsed_s"] = round(outcome["elapsed_s"], 3)
    return verdict


def judge(task, folder: Path, outcome: dict):
    from .audit import seal

    write_json(folder / "process.json", outcome)
    verdict = assess(task, folder, outcome)
    write_json(folder / "score.json", verdict)
    seal(folder)
    print(
        f"{folder.name}  {'PASS' if verdict['passed'] else 'FAIL'}  {json.dumps(verdict)}",
        flush=True,
    )
    return verdict


def summarize(root: Path, verdicts: list[dict], **details):
    summary = {
        "passed": bool(verdicts) and all(v["passed"] for v in verdicts),
        "trials": len(verdicts),
        "accepted": sum(v["passed"] for v in verdicts),
        **details,
    }
    write_json(root / "result.json", summary)
    return summary


def reference(task, root: Path, trial: Path, address: str):
    """Only bundled, trusted reference programs may use the host for a demo."""
    env = {**os.environ, "ARC_STATION": address, "ARC_JOB": str((root / "job").resolve())}
    entry = task.root / "reference" / "main.py"
    start = time.monotonic()
    with (trial / "production.log").open("xb") as log:
        try:
            proc = subprocess.run(
                [sys.executable, str(entry)],
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=task.timeout,
            )
            result = {"exit": proc.returncode, "timeout": False}
        except subprocess.TimeoutExpired:
            result = {"exit": None, "timeout": True}
    result["elapsed_s"] = time.monotonic() - start
    return result
