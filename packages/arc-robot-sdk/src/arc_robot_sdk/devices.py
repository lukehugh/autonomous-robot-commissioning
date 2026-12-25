"""Device interfaces. Units are SI. Rotations are scalar-first quaternions (w,x,y,z)."""

import time
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from .transport import DeviceError, Transport


@dataclass(frozen=True)
class Pose:
    position: Sequence[float]
    quaternion: Sequence[float]


@dataclass(frozen=True)
class Frame:
    rgb: NDArray[np.uint8]
    depth: NDArray[np.float32]
    sequence: int
    timestamp: float
    revision: int


class Device:
    def __init__(self, transport: Transport, name: str):
        self.name = name
        self._transport = transport

    def call(self, method: str, **params):
        return self._transport.call(self.name, method, **params)

    def get_info(self) -> dict:
        return self.call("get_info")


@dataclass(frozen=True)
class Motion:
    device: Device
    id: str

    def status(self) -> dict:
        return self.device.call("motion_status", motion_id=self.id)

    def wait(self, timeout: float = 30.0) -> dict:
        """Wait for completion or raise. A timeout never cancels the command."""
        deadline = time.monotonic() + timeout
        while True:
            state = self.status()
            if state["state"] == "done":
                return state
            if state["state"] != "running":
                raise DeviceError(state["state"], state["message"])
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Motion {self.id} still running")
            time.sleep(0.02)


class Actuator(Device):
    def get_status(self) -> dict:
        return self.call("get_status")

    def is_moving(self) -> bool:
        return self.get_status()["moving"]

    def stop(self) -> None:
        self.call("stop")


class Arm(Actuator):
    def get_joint_positions(self) -> list[float]:
        return self.call("get_joint_positions")

    def get_joint_velocities(self) -> list[float]:
        return self.call("get_joint_velocities")

    def get_tcp_pose(self) -> Pose:
        return Pose(**self.call("get_tcp_pose"))

    def move_joint(self, target: Sequence[float], speed: float = 1.0) -> Motion:
        return Motion(
            self, self.call("move_joint", target=list(map(float, target)), speed=float(speed))
        )

    def move_linear(self, target: Pose, speed: float = 0.15) -> Motion:
        return Motion(
            self,
            self.call(
                "move_linear",
                position=list(map(float, target.position)),
                quaternion=list(map(float, target.quaternion)),
                speed=float(speed),
            ),
        )

    def servo_joint(self, target: Sequence[float], duration: float = 0.1) -> Motion:
        return Motion(
            self,
            self.call("servo_joint", target=list(map(float, target)), duration=float(duration)),
        )


class Gripper(Actuator):
    def get_width(self) -> float:
        return self.call("get_width")

    def move(self, width: float, speed: float = 0.10) -> Motion:
        return Motion(self, self.call("move", width=float(width), speed=float(speed)))

    def open(self) -> Motion:
        return self.move(self.get_info()["max_width"])

    def close(self) -> Motion:
        return self.move(0.0)


class Camera(Device):
    def read(self, timeout: float = 5.0) -> Frame:
        """Latest RGB-D exposure. Retry only the idempotent warm-up response."""
        deadline = time.monotonic() + timeout
        while True:
            try:
                data = self.call("read")
                break
            except DeviceError as exc:
                if exc.code != "warming_up" or time.monotonic() >= deadline:
                    raise
                time.sleep(0.02)
        shape = (data.pop("height"), data.pop("width"))
        return Frame(
            rgb=np.frombuffer(data.pop("rgb"), dtype="u1").reshape(*shape, 3),
            depth=np.frombuffer(data.pop("depth"), dtype="<f4").reshape(shape),
            **data,
        )
