"""Find the missing position and gold spare from one surveyed exposure."""

import numpy as np
from arc_robot_sdk import Pose, Workstation


def locate(camera):
    frame, k = camera.read(), camera.get_info()
    v, u = np.nonzero(np.abs(frame.depth - 1.056) < 0.001)
    x = 0.42 + (u - k["cx"]) * 1.056 / k["fx"]
    y = -(v - k["cy"]) * 1.056 / k["fy"]
    spare = (y < -0.07) & (x > 0.32) & (x < 0.56) & (frame.rgb[v, u, 0] > 140)
    lane = x[abs(y - 0.14) < 0.02]
    gaps = [a for a in 0.284 + 0.041 * np.arange(2, 7) if not np.any(abs(lane - a) < 0.010)]
    if len(gaps) != 1 or spare.sum() < 60:
        raise RuntimeError("Cannot identify the gap or the spare")
    return [x[spare].mean(), y[spare].mean()], [gaps[0], 0.14]


def run(cell):
    pick, target = locate(cell.camera("overhead"))
    arm, jaws = cell.arm("arm_01"), cell.gripper("gripper_01")

    def go(xy, z, speed=0.30):
        arm.move_linear(Pose([*xy, z], [0, 1, 0, 0]), speed).wait()

    go(pick, 0.15)
    go(pick, 0.035, 0.17)
    jaws.close().wait()
    go(pick, 0.15, 0.14)
    go(target, 0.15)
    go(target, 0.039, 0.13)
    jaws.open().wait()
    go(target, 0.15, 0.16)
    arm.move_joint([0, -0.9, 0, -2.45, 0, 1.55, np.pi / 4], 1.6).wait()


if __name__ == "__main__":
    with Workstation.connect() as cell:
        run(cell)
