"""Scoring reads the same immutable evidence as the viewer."""

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from arc.sim.record import CADENCE, Replay

RUNNER_CHECKS = frozenset({"inspection", "program", "deadline"})


@dataclass
class Verdict:
    """Physical checks supplied by the task, before the runner adds its own."""

    checks: dict[str, bool | np.bool_]
    metrics: dict = field(default_factory=dict)

    def as_dict(self):
        if not isinstance(self.checks, dict) or not self.checks:
            raise ValueError("Invalid task verdict. Provide at least one named physical check.")
        checks = {}
        for name, value in self.checks.items():
            if not isinstance(name, str) or not name.strip():
                raise ValueError("Invalid task verdict. Check names must be nonempty strings.")
            if name in RUNNER_CHECKS:
                raise ValueError(f"Invalid task verdict. The runner reserves the name {name!r}.")
            if not isinstance(value, (bool, np.bool_)):
                raise ValueError(f"Invalid task verdict. Check {name!r} must be a boolean.")
            checks[name] = bool(value)
        if not isinstance(self.metrics, dict):
            raise ValueError("Invalid task verdict. Metrics must be a dictionary.")
        try:
            json.dumps(self.metrics, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("Invalid task verdict. Metrics must be finite JSON data.") from exc
        return {"passed": all(checks.values()), "checks": checks, "metrics": self.metrics}


def events(path: Path):
    with (path / "events.jsonl").open() as f:
        return [json.loads(line) for line in f]


class Trial:
    def __init__(self, path: Path):
        self.path = path
        self.events = events(path)
        self.log = Replay(path / "scene-0000")
        self.states = self.log.states
        self.model = self.log.model
        if any(e["event"] == "physics_fault" for e in self.events):
            raise ValueError("Invalid physics record")
        if (
            not self.events
            or self.events[-1]["event"] != "shutdown"
            or len(list(path.glob("scene-*"))) != 1
        ):
            raise ValueError("Incomplete trial or unexpected maintenance during production")
        stop = [e["t"] for e in self.events if e["event"] == "finish"]
        if len(stop) != 1:
            raise ValueError("Expected one independent end-of-job signal")
        self.exit_time = stop[0]
        times = self.states[:, 0]
        gaps = np.diff(times)
        tolerance = 1 / CADENCE + self.model.opt.timestep + 1e-9
        end = self.events[-1]["t"]
        if (
            not np.isfinite(self.states).all()
            or not 0 <= self.exit_time <= end
            or not 0 <= times[0] <= self.model.opt.timestep + 1e-9
            or (gaps <= 0).any()
            or (gaps > tolerance).any()
            or not -1e-9 <= end - times[-1] <= tolerance
        ):
            raise ValueError("Non-finite, unordered or truncated trajectory")

    def tail(self, seconds: float = 0.5):
        return self.states[self.states[:, 0] >= self.states[-1, 0] - seconds]

    def poses(self, name: str, seconds: float = 0.5):
        """Free-joint position and orientation (w,x,y,z) in the final time window."""
        joint = self.model.joint(name)
        start = 1 + joint.qposadr[0]
        return self.tail(seconds)[:, start : start + 7]

    def stable(self, name: str, seconds: float = 0.5):
        start = 1 + self.model.nq + self.model.joint(name).dofadr[0]
        v = self.tail(seconds)[:, start : start + 6]
        return bool(
            np.all(np.linalg.norm(v[:, :3], axis=1) < 0.01)
            and np.all(np.linalg.norm(v[:, 3:], axis=1) < 0.3)
        )

    def supported(self, geom: str, support: str, seconds: float = 0.5):
        """Require continuous, exclusive contact with the specified support."""
        end = self.states[-1, 0]
        supported = False
        for e in self.events:
            if e["event"] != "contact_end" or geom not in e["geoms"]:
                continue
            if e["t"] < end - seconds or e["start"] > end:
                continue
            if support not in e["geoms"]:
                return False
            if e["start"] <= end - seconds and e["t"] >= end - 1e-6:
                supported = True
        return supported
