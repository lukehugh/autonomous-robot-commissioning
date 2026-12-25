"""Server-side devices. All methods run on the physics owner thread."""

import inspect
import math
import uuid
from collections.abc import Callable
from typing import Any

import mujoco as mj
import numpy as np


class Rejected(Exception):
    """A request failed for a reason that may be disclosed through the public API."""

    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


def number(value, minimum: float, maximum: float, label: str) -> float:
    if type(value) not in (float, int) or not minimum <= value <= maximum:
        raise Rejected("invalid", f"{label} must be in [{minimum}, {maximum}]")
    return float(value)


def vector(value, n: int, label: str) -> np.ndarray:
    if (
        not isinstance(value, list)
        or len(value) != n
        or any(type(x) not in (float, int) or not math.isfinite(x) for x in value)
    ):
        raise Rejected("invalid", f"{label} must contain {n} finite numbers")
    return np.array(value, dtype=float)


class Device:
    kind = "device"

    def __init__(self, model: mj.MjModel, data: mj.MjData):
        self.model, self.data = model, data
        self._methods: dict[str, Callable] = {}
        self.expose(self.get_info)

    def expose(self, *methods):
        for method in methods:
            self._methods[method.__name__] = method

    def dispatch(self, method: str, params: dict):
        if method not in self._methods:
            raise Rejected("unknown_method", "No such public method")
        fn = self._methods[method]
        try:
            inspect.signature(fn).bind(**params)
        except TypeError as exc:
            raise Rejected("invalid", "Invalid method arguments") from exc
        return fn(**params)

    def get_info(self):
        return {"type": self.kind}

    def update(self):
        """Update actuators at the beginning of a physics step."""

    def inherit(self, old: "Device"):
        """Preserve device-specific history during a maintenance shutdown."""


class Actuator(Device):
    def __init__(self, model, data):
        super().__init__(model, data)
        self.motion: str | None = None
        self.history: dict[str, dict[str, Any]] = {}
        self.start_time = self.duration = 0.0
        self.expose(self.motion_status, self.get_status, self.stop)

    def get_status(self):
        return {"moving": self.motion is not None, "motion_id": self.motion}

    def motion_status(self, motion_id: str):
        if not isinstance(motion_id, str) or motion_id not in self.history:
            raise Rejected("unknown_motion", "No recent motion with this ID")
        # The network worker may serialize after the next step updates history.
        # Return the same snapshot the journal sees at dispatch time.
        return self.history[motion_id].copy()

    def available(self):
        if self.motion:
            raise Rejected("busy", "A motion is already running")

    def begin(self, duration: float):
        self.available()
        self.start_time = self.data.time
        self.duration = max(self.model.opt.timestep, float(duration))
        self.motion = uuid.uuid4().hex
        if len(self.history) >= 128:
            self.history.pop(next(iter(self.history)))
        self.history[self.motion] = {"state": "running", "message": "", "started": self.start_time}
        return self.motion

    def finish(self, state="done", message=""):
        if self.motion:
            self.history[self.motion].update(state=state, message=message, ended=self.data.time)
            self.motion = None

    def hold(self):
        raise NotImplementedError

    def stop(self):
        self.hold()
        self.finish("stopped", "Motion stopped by operator")

    def inherit(self, old):
        if isinstance(old, Actuator):
            self.history = {k: v.copy() for k, v in old.history.items()}
            if old.motion:
                self.history[old.motion].update(
                    state="interrupted", message="Maintenance", ended=self.data.time
                )
                self.hold()


class ParallelGripper(Actuator):
    """Symmetric jaw commands. Contact compliance is supplied by the joint drives."""

    kind = "gripper"

    def __init__(self, model, data, *, joints, drives, max_width=0.08):
        super().__init__(model, data)
        self.q = [model.joint(n).qposadr[0] for n in joints]
        self.u = [model.actuator(n).id for n in drives]
        self.max_width = max_width
        self.hold()
        self.expose(self.get_width, self.move)

    def get_info(self):
        return {**super().get_info(), "max_width": self.max_width, "max_speed": 0.20}

    def get_width(self):
        return float(sum(self.data.qpos[self.q]))

    def move(self, width, speed=0.1):
        self.available()
        self.width = number(width, 0, self.max_width, "width")
        self.start = self.get_width()
        return self.begin(abs(self.width - self.start) / number(speed, 0.001, 0.20, "speed"))

    def hold(self):
        self.data.ctrl[self.u] = self.data.qpos[self.q]

    def update(self):
        if self.motion:
            t = (self.data.time - self.start_time) / self.duration
            self.data.ctrl[self.u] = (self.start + (self.width - self.start) * min(t, 1.0)) / 2
            if self.data.time - self.start_time >= self.duration + 0.10:
                self.finish()


class Camera(Device):
    kind = "camera"

    def __init__(self, model, data, *, camera: str, width=640, height=480, fps=30):
        super().__init__(model, data)
        self.camera = camera
        self.width, self.height, self.fps = width, height, fps
        self.focal = height / (2 * math.tan(math.radians(model.camera(camera).fovy[0]) / 2))
        self.frame = None
        self.expose(self.read)

    def get_info(self):
        return {
            **super().get_info(),
            "width": self.width,
            "height": self.height,
            "fps": self.fps,
            "fx": self.focal,
            "fy": self.focal,
            "cx": (self.width - 1) / 2,
            "cy": (self.height - 1) / 2,
        }

    def read(self):
        if self.frame is None:
            raise Rejected("warming_up", "Waiting for first exposure")
        return self.frame
