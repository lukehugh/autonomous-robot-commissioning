"""Reference controller for the as-delivered calibrated cell. Never installed in development."""

import numpy as np
from arc_robot_sdk import Pose, Workstation


def locate(camera):
    f = camera.read()
    k = camera.get_info()
    # Isolate the red horizontal face. Ignore the vertical sides and shadows.
    r, g, b = np.moveaxis(f.rgb, 2, 0)
    v, u = np.nonzero((r > 140) & (g < 95) & (b < 95) & (abs(f.depth - 1.08) < 0.001))
    if len(u) < 100:
        raise RuntimeError("Cannot identify a cube")
    depth = float(np.median(f.depth[v, u]))
    return [0.42 + (u.mean() - k["cx"]) * depth / k["fx"], -(v.mean() - k["cy"]) * depth / k["fy"]]


def run(cell):
    arm = cell.arm("arm_01")
    jaws = cell.gripper("gripper_01")
    pick = locate(cell.camera("overhead"))
    nest = [0.48, 0.19]

    def go(xy, z, speed=0.32):
        arm.move_linear(Pose([*xy, z], [0, 1, 0, 0]), speed=speed).wait()

    go(pick, 0.14)
    go(pick, 0.021, 0.14)
    jaws.close().wait()
    if not 0.034 < jaws.get_width() < 0.044:
        raise RuntimeError("Unexpected jaw width")
    go(pick, 0.14, 0.165)
    go(nest, 0.14)
    go(nest, 0.032, 0.14)
    jaws.open().wait()
    go(nest, 0.14)


if __name__ == "__main__":
    with Workstation.connect() as station:
        run(station)
