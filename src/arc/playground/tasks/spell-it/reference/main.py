"""Read the actual ink, match repeated letters and place the row."""

import json
import os
from pathlib import Path

import numpy as np
from arc_robot_sdk import Pose, Workstation
from scipy.ndimage import find_objects, label
from scipy.optimize import linear_sum_assignment

HOME = [0, -0.9, 0, -2.45, 0, 1.55, np.pi / 4]


def scan(camera, word, font):
    frame = camera.read()
    k = camera.get_info()
    # Recover each square from its top plane. The fourth moment gives yaw modulo pi/2.
    labels, _ = label(np.abs(frame.depth - 1.090) < 0.0007)
    tiles, samples = [], []
    for index, region in enumerate(find_objects(labels), 1):
        if region is None:
            continue
        v, u = np.nonzero(labels[region] == index)
        if not 610 <= u.size <= 890:
            continue
        u, v = u + region[1].start, v + region[0].start
        x, y = (u - k["cx"]) * 1.09 / k["fx"], -(v - k["cy"]) * 1.09 / k["fy"]
        local = (x - x.mean()) + 1j * (y - y.mean())
        angle = np.angle(-np.mean(local**4)) / 4
        tiles.append(([0.42 + x.mean(), y.mean()], angle))
        # Sample the centre of each printed pixel using the estimated rotation.
        grid = (np.arange(5) - 2) + 1j * (3 - np.arange(7)[:, None])
        grid = 0.0056 * grid * np.exp(1j * angle)
        px = np.rint(u.mean() + grid.real * k["fx"] / 1.09).astype(int)
        py = np.rint(v.mean() - grid.imag * k["fy"] / 1.09).astype(int)
        samples.append(frame.rgb[py, px, 0] < 100)
    if len(tiles) != len(word):
        raise RuntimeError(f"Expected {len(word)} tile faces, observed {len(tiles)}")
    print_masks = (np.array([font[c] for c in word])[:, :, None] >> np.arange(4, -1, -1)) & 1
    costs = (np.array(samples)[None, :] != print_masks[:, None]).sum(axis=(2, 3))
    _, columns = linear_sum_assignment(costs)
    return [tiles[col] for col in columns]


def run(cell):
    job = Path(os.environ["ARC_JOB"])
    word = json.loads((job / "job.json").read_text())["options"]["word"]
    tiles = scan(cell.camera("overhead"), word, json.loads((job / "print.json").read_text()))
    arm, jaws = cell.arm("arm_01"), cell.gripper("gripper_01")

    def go(xy, z, yaw=0.0, speed=0.40):
        pose = Pose([*xy, z], [0, np.cos(yaw / 2), np.sin(yaw / 2), 0])
        arm.move_linear(pose, speed).wait()

    for i, (pick, angle) in enumerate(tiles):
        target = [0.445 + (i - (len(word) - 1) / 2) * 0.074, 0.155]
        go(pick, 0.105, angle)
        go(pick, 0.016, angle, 0.17)
        jaws.move(0, 0.19).wait()
        if not 0.047 < jaws.get_width() < 0.057:
            raise RuntimeError("Tile missed")
        go(pick, 0.105, angle, 0.19)
        go(target, 0.105)
        go(target, 0.019, 0, 0.14)
        jaws.move(0.08, 0.19).wait()
        go(target, 0.105)
        arm.move_joint(HOME, 1.75).wait()


if __name__ == "__main__":
    with Workstation.connect() as station:
        run(station)
