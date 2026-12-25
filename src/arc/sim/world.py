"""Trusted, Python-defined workstations. One World owns one mutable MjData."""

import mujoco as mj
import numpy as np

from .devices import Device, Rejected


class World:
    def __init__(self, xml: str, assets: dict[str, bytes] | None = None):
        self.xml, self.assets = xml, assets or {}
        self.model = mj.MjModel.from_xml_string(self.xml, self.assets)
        self.data = mj.MjData(self.model)
        self.devices: dict[str, Device] = {}
        self.revision = 0
        self.systems: dict[str, Device] = {}
        self.events: list[tuple[str, float, dict]] = []

    def emit(self, kind: str, **fields):
        """Timestamp trusted equipment events on the same clock as the physical state."""
        self.events.append((kind, self.data.time, fields))

    def register(self, name: str, device: Device):
        if not name or name in self.devices or device.data is not self.data:
            raise ValueError(f"Invalid or duplicate device binding: {name}")
        self.devices[name] = device

    def call(self, device: str, method: str, params: dict):
        if device == "" and method == "list_devices" and not params:
            return {k: v.kind for k, v in self.devices.items()}
        if device not in self.devices:
            raise Rejected("unknown_device", "Unknown device")
        return self.devices[device].dispatch(method, params)

    def step(self):
        for device in (*self.devices.values(), *self.systems.values()):
            device.update()
        mj.mj_step(self.model, self.data)

    def inherit(self, old: "World", changed: set[str]):
        """Named, unchanged joints and drives carry over. Keep the old world intact."""
        if self.model.opt.timestep != old.model.opt.timestep:
            raise ValueError("Cannot change physics timestep during maintenance")
        self.data.time = old.data.time
        for i in range(old.model.njnt):
            src = old.model.joint(i)
            name = src.name
            if not name:
                raise ValueError("Migration requires named joints")
            if name in changed:
                continue
            try:
                dst = self.model.joint(name)
            except KeyError:
                # Removed equipment has no state to inherit.
                continue
            if dst.type[0] != src.type[0]:
                raise ValueError(f"Incompatible joint {name}")
            for field in ("qpos", "qvel"):
                getattr(self.data.joint(name), field)[:] = getattr(old.data.joint(name), field)
        drives = {self.model.actuator(j).name for j in range(self.model.nu)}
        for i in range(old.model.nu):
            name = old.model.actuator(i).name
            if not name:
                raise ValueError("Migration requires named actuators")
            if name in drives:
                self.data.actuator(name).ctrl[:] = old.data.actuator(name).ctrl
        for name, device in self.devices.items():
            if name in old.devices:
                device.inherit(old.devices[name])
        if not changed:
            for name, system in self.systems.items():
                if name in old.systems:
                    system.inherit(old.systems[name])
        self.revision = old.revision + 1
        mj.mj_forward(self.model, self.data)
        if not np.isfinite(self.data.qacc).all():
            raise ValueError("Nonfinite state")
