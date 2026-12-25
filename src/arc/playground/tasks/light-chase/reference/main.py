"""Watch the panel between presses. No direct access to the button circuit."""

import time

import numpy as np
from arc_robot_sdk import Pose, Workstation


def active(camera, ready_at):
    # The latest exposure can still show the arm over the panel.
    deadline = time.monotonic() + 5
    frame = camera.read()
    while frame.timestamp < ready_at:
        if time.monotonic() >= deadline:
            raise TimeoutError("No overhead exposure since the last motion completed")
        time.sleep(0.05)
        frame = camera.read()

    r, g, b = np.moveaxis(frame.rgb, 2, 0)
    v, u = np.nonzero((r < 60) & (g > 130) & (b > 125))
    if len(v) < 100:
        return None
    k = camera.get_info()
    z = np.median(frame.depth[v, u])
    return [0.42 + (u.mean() - k["cx"]) * z / k["fx"], -(v.mean() - k["cy"]) * z / k["fy"]]


def run(cell):
    arm = cell.arm("arm_01")
    camera = cell.camera("overhead")
    home = [0, -0.9, 0, -2.45, 0, 1.55, np.pi / 4]
    ready_at = cell.gripper("gripper_01").move(0, 0.18).wait()["ended"]
    for _ in range(5):
        xy = active(camera, ready_at)
        if xy is None:
            raise RuntimeError("Light missing")
        for z, speed in [(0.083, 0.45), (0.049, 0.12), (0.083, 0.16)]:
            arm.move_linear(Pose([*xy, z], [0, 1, 0, 0]), speed).wait()
        ready_at = arm.move_joint(home, 1.8).wait()["ended"]


if __name__ == "__main__":
    with Workstation.connect() as cell:
        run(cell)
