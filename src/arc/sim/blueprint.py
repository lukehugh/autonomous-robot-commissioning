"""Bounded equipment data received from a disconnected Python build."""

import math
import re
from xml.etree import ElementTree as ET

import mujoco as mj
import numpy as np

from .devices import Camera, Device, Rejected, number

MAX_XML_BYTES = 256 * 1024
SECTIONS = {
    "worldbody": {"body", "geom", "joint", "freejoint", "inertial", "site", "camera", "light"},
    "asset": {"mesh", "material"},
    "actuator": {"motor", "position", "velocity"},
    "sensor": {"rangefinder", "touch", "jointpos", "jointvel", "force", "torque"},
}


def parse_equipment(xml: str) -> ET.Element:
    """No file resolution, tracking cameras, engine extensions or order references."""
    if not isinstance(xml, str) or len(xml.encode()) > MAX_XML_BYTES or "<!" in xml:
        raise ValueError("Expected self-contained equipment MJCF under 256 KiB")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as err:
        raise ValueError("Malformed MJCF") from err
    if (
        root.tag != "mujoco"
        or root.attrib
        or len(root) != len(SECTIONS)
        or {element.tag for element in root} != SECTIONS.keys()
    ):
        raise ValueError("Expected exactly worldbody, asset, actuator and sensor")
    if sum(1 for _ in root.iter()) > 1024:
        raise ValueError("Too many equipment elements")
    body = root.find("worldbody")
    bindings = {
        tag: {item.get("name") for item in body.iter(tag) if item.get("name")}
        for tag in ("joint", "site")
    }
    for section in root:
        if section.attrib:
            raise ValueError("Unexpected attributes on equipment section")
        for node in section.iter():
            if node is section:
                continue
            if node.tag not in SECTIONS[section.tag] or (section.tag != "worldbody" and len(node)):
                raise ValueError(f"Unsupported equipment element {node.tag}")
            if node.get("name", "").startswith("order_"):
                raise ValueError("Names starting with order_ are reserved")
            if any(
                k in node.attrib
                for k in (
                    "file",
                    "plugin",
                    "target",
                    "refname",
                    "objname",
                    "jointinparent",
                    "refsite",
                    "cranksite",
                    "slidersite",
                    "tendon",
                    "body",
                    "hfield",
                    "texture",
                )
            ):
                raise ValueError("External files and target tracking are unavailable")
            if any(node.get(k) not in names for k, names in bindings.items() if k in node.attrib):
                raise ValueError("Drives and sensors may bind to installed equipment only")
            if node.get("mocap") or node.get("mode", "fixed") != "fixed":
                raise ValueError("Install physical equipment only")
            if node.tag == "geom" and node.get("type") == "plane":
                raise ValueError("Use finite equipment geometry")
            for value in node.attrib.values():
                if any(t.lower().lstrip("+-") in {"nan", "inf", "infinity"} for t in value.split()):
                    raise ValueError("Non-finite equipment value")
    return root


class Sensor(Device):
    kind = "sensor"

    def __init__(self, model, data, index):
        super().__init__(model, data)
        self.index = index
        self.expose(self.read)

    def read(self):
        values = self.data.sensor(self.index).data
        if not np.isfinite(values).all():
            raise Rejected("invalid_reading", "Non-finite sensor reading")
        return values.tolist()


class Drive(Device):
    kind = "drive"

    def __init__(self, model, data, index):
        super().__init__(model, data)
        self.index = index
        self.limits = model.actuator_ctrlrange[index].tolist()
        if not model.actuator_ctrllimited[index] or not all(map(math.isfinite, self.limits)):
            raise ValueError("Each added drive needs a finite ctrlrange")
        self.expose(self.set_control)

    def get_info(self):
        return {**super().get_info(), "ctrlrange": self.limits}

    def set_control(self, value):
        self.data.ctrl[self.index] = number(value, *self.limits, "value")


def bind_instruments(world, *, built_in_drives):
    """Expose named physical interfaces to the existing generic SDK."""
    m, d = world.model, world.data

    def register(name, device):
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", name):
            raise ValueError("New hardware needs stable names")
        world.register(name, device)

    if m.ncam > 6 or m.nv > 128 or m.nsensor > 128 or m.nu > 128:
        raise ValueError("Model exceeds the single-cell resources")
    existing = {dev.camera for dev in world.devices.values() if isinstance(dev, Camera)}
    for i in range(m.ncam):
        name = m.camera(i).name
        if name not in existing:
            register(name, Camera(m, d, camera=name))
    for i in range(m.nsensor):
        if (
            m.sensor_objtype[i] == mj.mjtObj.mjOBJ_JOINT
            and m.jnt_type[m.sensor_objid[i]] == mj.mjtJoint.mjJNT_FREE
        ):
            raise ValueError("No free-body state access")
        register(m.sensor(i).name, Sensor(m, d, i))
    for i in range(m.nu):
        if m.actuator(i).name in built_in_drives:
            continue
        if m.actuator_trntype[i] != mj.mjtTrn.mjTRN_JOINT:
            raise ValueError("Expected a joint drive")
        register(m.actuator(i).name, Drive(m, d, i))
    if any(not m.joint(i).name for i in range(m.njnt)) or not np.isfinite(d.qacc).all():
        raise ValueError("Need named joints and finite initial state")
