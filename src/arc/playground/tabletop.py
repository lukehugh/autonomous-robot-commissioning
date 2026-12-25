"""Build the supplied bench around a task and an independently editable installation."""

from pathlib import Path
from xml.etree import ElementTree as ET

import mujoco as mj
import numpy as np

from arc.benchmark import Task
from arc.sim import Arm, ParallelGripper, World
from arc.sim.blueprint import bind_instruments, parse_equipment

from .equipment.station import blueprint

HERE = Path(__file__).parent


def vec(values):
    return " ".join(f"{x:.9g}" for x in values)


def box(parent, name, xyz, dimensions, color, **extra):
    """A solid specified by full side lengths."""
    return ET.SubElement(
        parent,
        "geom",
        name=name,
        type="box",
        pos=vec(xyz),
        size=vec(n / 2 for n in dimensions),
        rgba=color,
        **extra,
    )


def paint(parent, name, xyz, size, color):
    """A printed mark has no mass or contact response."""
    return box(parent, name, xyz, size, color, contype="0", conaffinity="0", mass="0")


def part(parent, name, xy, size, color, *, yaw=0.0, density=760):
    """Uniform solid. MuJoCo integrates the box inertia from the specified density."""
    body = ET.SubElement(
        parent, "body", name=name, pos=vec([*xy, size[2] / 2 + 0.0001]), euler=vec([0, 0, yaw])
    )
    ET.SubElement(body, "freejoint", name="order_" + name)
    box(
        body,
        name,
        (0, 0, 0),
        size,
        color,
        density=str(density),
        condim="4",
        friction=".90 .003 .0001",
        solref=".006 1",
        solimp=".96 .99 .001",
    )
    return body


def bind_panda(world):
    m, d = world.model, world.data
    drives = [f"drive{i}" for i in range(1, 8)]
    jaws = ["jaw1", "jaw2"]
    names = {m.actuator(i).name for i in range(m.nu)}
    built_in = set()
    if set(drives) <= names:
        joints = [f"joint{i}" for i in range(1, 8)]
        world.register("arm_01", Arm(m, d, joints=joints, drives=drives, tcp="tcp"))
        built_in.update(drives)
    if set(jaws) <= names:
        fingers = ["finger_joint1", "finger_joint2"]
        world.register("gripper_01", ParallelGripper(m, d, joints=fingers, drives=jaws))
        built_in.update(jaws)
    return built_in


def assemble(design):
    root = ET.parse(HERE / "scene.xml").getroot()
    lib = ET.parse(HERE / "equipment" / "panda.xml").getroot()
    root.append(lib.find("default"))
    asset = lib.find("asset")
    asset.extend(design.find("asset"))
    root.append(asset)
    body = root.find("worldbody")
    body.extend(design.find("worldbody"))
    if all(body.find(f".//body[@name='{n}']") is not None for n in ("link0", "link1")):
        root.append(lib.find("contact"))
    root.extend([design.find("actuator"), design.find("sensor")])
    return root


class Tabletop(Task):
    """Task authors add their order to the bench. Equipment can change between trials."""

    equipment = HERE / "equipment"
    camera = "overhead"

    def manual(self):
        return (HERE / "devices.md").read_text()

    def populate(self, scene: ET.Element, rng: np.random.Generator):
        """Add trusted order geometry to worldbody. Prefix order joints with order_."""

    def attach(self, world: World, rng: np.random.Generator):
        """Optionally bind per-step equipment logic using world.systems or world.register."""

    def build(self, seed, layout):
        rng = np.random.default_rng(seed)
        design = parse_equipment(layout["blueprint"]) if "blueprint" in layout else blueprint()
        root = assemble(design)
        self.populate(root.find("worldbody"), rng)
        assets = {
            p.name: p.read_bytes() for p in (self.equipment / "assets").iterdir() if p.is_file()
        }
        world = World(ET.tostring(root, encoding="unicode"), assets)
        built_in = bind_panda(world)
        self.attach(world, rng)
        mj.mj_forward(world.model, world.data)
        bind_instruments(world, built_in_drives=built_in)
        return world

    def revise(self, config, request):
        if set(request) != {"blueprint"}:
            raise ValueError("Expected an equipment design")
        return dict(request), set()
