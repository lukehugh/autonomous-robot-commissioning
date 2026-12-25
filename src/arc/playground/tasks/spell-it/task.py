"""Loose letterpress tiles. Every letter is a physical part with visible ink."""

import json
import re

import numpy as np
from scipy.spatial.transform import Rotation

from arc.benchmark import Verdict
from arc.playground.tabletop import Tabletop, paint, part

PITCH = 0.074
DOT = 0.0056


def print_letter(body, name, rows):
    for j, bits in enumerate(rows):
        for run in re.finditer("1+", f"{bits:05b}"):
            mid = (run.start() + run.end() - 1) / 2
            paint(
                body,
                f"ink_{name}_{j}_{run.start()}",
                [(mid - 2) * DOT, (3 - j) * DOT, 0.01506],
                [len(run[0]) * DOT, DOT, 0.00012],
                ".035 .09 .14 1",
            )


class Challenge(Tabletop):
    title = "Spell It"
    timeout = 105

    def __init__(self, root, options):
        self.word = options.get("word", "ARC").upper()
        if not re.fullmatch("[A-Z]{2,5}", self.word):
            raise ValueError("Choose two to five letters A-Z")
        super().__init__(root, {"word": self.word})
        self.targets = np.array(
            [[0.445 + (i - (len(self.word) - 1) / 2) * PITCH, 0.155] for i in range(len(self.word))]
        )

    def order(self):
        return super().order().replace("ARC", self.word)

    def populate(self, scene, rng):
        slots = [(x, y) for y in (-0.224, -0.069) for x in (0.335, 0.45, 0.565)]
        rows = json.loads((self.root / "spec" / "print.json").read_text())
        for i, (letter, source, goal) in enumerate(
            zip(self.word, rng.permutation(slots)[: len(self.word)], self.targets, strict=True)
        ):
            name = f"tile{i}"
            xy = source + rng.uniform(-0.009, 0.009, 2)
            body = part(
                scene,
                name,
                xy,
                [0.054, 0.054, 0.030],
                ".98 .94 .79 1",
                yaw=rng.uniform(-0.32, 0.32),
                density=640,
            )
            print_letter(body, name, rows[letter])
            x, y = goal
            for sign in (-1, 1):
                for side, dx, dy, w, h in (
                    ("h", 0, 0.031, 0.063, 0.002),
                    ("v", 0.031, 0, 0.002, 0.060),
                ):
                    paint(
                        scene,
                        f"slot_{side}_{i}_{sign}",
                        [x + sign * dx, y + sign * dy, 0.00012],
                        [w, h, 0.00024],
                        ".36 .75 1 1",
                    )

    def score(self, trial):
        names = [f"tile{i}" for i in range(len(self.word))]
        poses = np.stack([trial.poses("order_" + name) for name in names])
        # Sort the delivered row so that identical copies are interchangeable.
        indices = poses[:, -1, 0].argsort()
        word = "".join(self.word[i] for i in indices)
        error = np.linalg.norm(poses[indices, :, :2] - self.targets[:, None, :], axis=2)
        rotations = Rotation.from_quat(poses[:, :, 3:].reshape(-1, 4), scalar_first=True)
        angle = np.rad2deg(rotations.magnitude()).max()
        return Verdict(
            {
                "spelling": word == self.word,
                "centres": error.max() <= 0.008,
                "orientation": angle <= 7,
                "height": np.abs(poses[:, :, 2] - 0.015).max() <= 0.002,
                "released": all(trial.supported(g, "bench") for g in names),
                "settled": all(trial.stable("order_" + g) for g in names),
            },
            {
                "row": word,
                "offset_mm": round(float(error.max() * 1000), 2),
                "angle_deg": round(float(angle), 2),
            },
        )
