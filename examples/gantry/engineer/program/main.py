"""Standalone delivery for the example XYZ table. Operate it with the public SDK."""

import time

import numpy as np
from arc_robot_sdk import Workstation


def locate(camera):
    f, k = camera.read(), camera.get_info()
    r, g, b = np.moveaxis(f.rgb, 2, 0)
    v, u = np.nonzero((r > 125) & (g < 90) & (b < 90) & (abs(f.depth - 1.08) < 0.001))
    if len(u) < 100:
        raise RuntimeError("No cube visible")
    return [0.42 + (u.mean() - k["cx"]) * 1.08 / k["fx"], -(v.mean() - k["cy"]) * 1.08 / k["fy"]]


def run(cell):
    motors = [cell.device("set_" + ax) for ax in "xyz"]
    encoders = [cell.device("read_" + ax) for ax in "xyz"]
    jaws = cell.gripper("gripper_01")
    origin = np.array([0.44, 0, 0.19])

    def read():
        return np.array([s.call("read")[0] for s in encoders]) + origin

    def move(xy, z):
        start = read()
        delta = np.array([*xy, z]) - start
        duration = max(0.16, np.linalg.norm(delta) / 0.28)
        before = time.monotonic()
        while True:
            t = min(1, (time.monotonic() - before) / duration)
            target = start + t * t * (3 - 2 * t) * delta - origin
            for drive, value in zip(motors, target, strict=True):
                drive.call("set_control", value=float(np.clip(value, -0.26, 0.26)))
            if t == 1:
                break
            time.sleep(0.006)
        time.sleep(0.14)
        if np.linalg.norm(read() - origin - target) > 0.003:
            raise RuntimeError("Travel obstructed")

    pick = locate(cell.camera("overhead"))
    drop = [0.48, 0.19]
    move(pick, 0.12)
    move(pick, 0.021)
    jaws.close().wait()
    move(pick, 0.12)
    move(drop, 0.12)
    move(drop, 0.032)
    jaws.open().wait()
    move(drop, 0.14)


if __name__ == "__main__":
    with Workstation.connect() as ws:
        run(ws)
