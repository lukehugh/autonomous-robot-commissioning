"""Spring-loaded buttons. A moving, contact-free lens shows which button is lit."""

from xml.etree import ElementTree as ET

import numpy as np

from arc.benchmark import Verdict
from arc.playground.tabletop import Tabletop, box, vec
from arc.sim import Device

GRID = [(x, y) for y in (0.12, 0, -0.12) for x in (0.33, 0.45, 0.57)]
GOAL = 5


def disc(parent, name, xyz, radius, height, color, **attrib):
    return ET.SubElement(
        parent,
        "geom",
        name=name,
        pos=vec(xyz),
        type="cylinder",
        size=vec([radius, height / 2]),
        rgba=color,
        **attrib,
    )


class Panel(Device):
    def __init__(self, world, rng):
        super().__init__(world.model, world.data)
        self.indices = [self.model.joint(f"order_key{i}").qposadr[0] for i in range(len(GRID))]
        self.lens = self.model.body("indicator").mocapid[0]
        self.world = world
        self.rng = rng
        self.active = int(rng.integers(len(GRID)))
        self.streak = 0
        self.pressed = set()
        self.since = None
        self.delay = 0.0

    def inherit(self, old):
        self.rng, self.active, self.streak = old.rng, old.active, old.streak
        self.pressed, self.since = old.pressed.copy(), old.since
        self.delay = old.delay
        self.display(self.data.qpos[self.indices])

    def display(self, displacement):
        # Store the lens in the recorded state so replays and RGB-D agree.
        self.data.mocap_pos[self.lens] = (
            [*GRID[self.active], 0.0475 - displacement[self.active]]
            if self.streak < GOAL
            else [0, 0, -1]
        )

    def update(self):
        if self.streak == GOAL:
            return
        t = self.data.time
        if self.since is None:
            self.since = t
            self.world.emit("light", key=self.active)
        q = self.data.qpos[self.indices]
        down = set(np.flatnonzero(q >= 0.006).tolist())
        if down and not self.pressed:
            self.delay = t - self.since
        self.pressed |= down
        # Write one decision per press/release cycle, including any chord.
        if self.pressed and q.max() < 0.003:
            correct = self.pressed == {self.active}
            self.streak = self.streak + 1 if correct else 0
            self.world.emit(
                "press",
                keys=sorted(self.pressed),
                key=self.active,
                correct=correct,
                streak=self.streak,
                reaction_s=self.delay,
            )
            self.pressed.clear()
            if self.streak < GOAL:
                self.active = (self.active + int(self.rng.integers(1, len(GRID)))) % len(GRID)
                self.world.emit("light", key=self.active)
                self.since = t
        self.display(q)


class Challenge(Tabletop):
    title = "Light Chase"
    timeout = 55

    def populate(self, scene, rng):
        box(scene, "console", (0.45, 0, 0.004), (0.376, 0.376, 0.008), ".095 .133 .19 1")
        for i, (x, y) in enumerate(GRID):
            disc(scene, f"bezel{i}", (x, y, 0.009), 0.047, 0.002, ".34 .42 .51 1")
            button = ET.SubElement(scene, "body", name=f"button{i}", pos=vec([x, y, 0.035]))
            ET.SubElement(
                button,
                "joint",
                name=f"order_key{i}",
                type="slide",
                axis="0 0 -1",
                range="0 .013",
                stiffness="450",
                damping="5",
            )
            # The solid 50 g cap also serves as the plunger. The bezel is on the console.
            disc(button, f"key{i}", (0, 0, 0), 0.038, 0.024, ".19 .25 .34 1", mass=".05")
        lens = ET.SubElement(scene, "body", name="indicator", mocap="true", pos="0 0 -1")
        disc(lens, "lamp", (0, 0, 0), 0.034, 0.0006, ".02 1 .82 1", contype="0", conaffinity="0")

    def attach(self, world, rng):
        panel = Panel(world, rng)
        world.systems["panel"] = panel
        panel.display(world.data.qpos[panel.indices])

    def score(self, trial):
        presses = [e for e in trial.events if e["event"] == "press" and e["t"] <= trial.exit_time]
        streak = presses[-1]["streak"] if presses else 0
        delays = [e["reaction_s"] for e in presses if e["correct"]]
        return Verdict(
            {"five_in_a_row": streak == GOAL},
            {
                "streak": streak,
                "incorrect": len(presses) - len(delays),
                "mean_response_s": round(float(np.mean(delays)), 3) if delays else None,
            },
        )
