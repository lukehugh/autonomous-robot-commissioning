"""Python SDK for networked workstations. No simulator dependency."""

import os
from typing import Self

from .devices import Arm, Camera, Device, Frame, Gripper, Motion, Pose
from .transport import DeviceError, Transport

__all__ = [
    "Arm",
    "Camera",
    "Device",
    "DeviceError",
    "Frame",
    "Gripper",
    "Motion",
    "Pose",
    "Workstation",
]


class Workstation:
    def __init__(self, transport: Transport):
        self._transport = transport

    @classmethod
    def connect(cls, address: str | None = None, timeout: float = 5.0) -> Self:
        address = address or os.environ.get("ARC_STATION", "127.0.0.1:8000")
        client = cls(Transport(address, timeout))
        try:
            client.list_devices()
        except Exception:
            client.close()
            raise
        return client

    def list_devices(self) -> dict[str, str]:
        return self._transport.call("", "list_devices")

    def device(self, name: str) -> Device:
        kind = self.list_devices()[name]
        devices = {
            "arm": Arm,
            "gripper": Gripper,
            "camera": Camera,
        }
        return devices.get(kind, Device)(self._transport, name)

    def arm(self, name: str) -> Arm:
        return self._typed(name, Arm)

    def gripper(self, name: str) -> Gripper:
        return self._typed(name, Gripper)

    def camera(self, name: str) -> Camera:
        return self._typed(name, Camera)

    def _typed[T: Device](self, name: str, expected: type[T]) -> T:
        device = self.device(name)
        if not isinstance(device, expected):
            raise TypeError(f"{name} is not a {expected.__name__}")
        return device

    def close(self):
        self._transport.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
