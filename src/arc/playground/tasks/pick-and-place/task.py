"""An introductory order. The acceptance test makes no reference to a robot."""

import numpy as np

from arc.benchmark import Verdict
from arc.playground.tabletop import Tabletop, box, part

CENTER = (0.480, 0.190)


class Challenge(Tabletop):
    title = "Pick and Place"
    timeout = 35

    def populate(self, scene, rng):
        xy = rng.uniform([0.35, -0.235], [0.54, -0.105])
        part(scene, "cube", xy, [0.04] * 3, ".94 .12 .08 1", density=1000)
        x, y = CENTER
        box(scene, "tray", (x, y, 0.003), (0.12, 0.12, 0.006), ".06 .40 1 1")
        for i, sign in enumerate((-1, 1)):
            box(
                scene,
                f"rail_x{i}",
                (x + 0.057 * sign, y, 0.011),
                (0.006, 0.12, 0.010),
                ".04 .22 .78 1",
            )
            box(
                scene,
                f"rail_y{i}",
                (x, y + 0.057 * sign, 0.011),
                (0.108, 0.006, 0.010),
                ".04 .22 .78 1",
            )

    def score(self, trial):
        poses = trial.poses("order_cube")
        error = np.linalg.norm(poses[:, :2] - CENTER, axis=1).max()
        return Verdict(
            {
                "centred": error <= 0.015,
                "height": np.max(np.abs(poses[:, 2] - 0.026)) <= 0.002,
                "settled": trial.stable("order_cube"),
                "released": trial.supported("cube", "tray"),
            },
            {"offset_mm": round(float(error * 1000), 2)},
        )
