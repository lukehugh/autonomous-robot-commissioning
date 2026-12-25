#!/usr/bin/env python3
import os
import json
import time
import math
from collections import Counter

import numpy as np
from scipy import ndimage, optimize
from scipy.spatial.transform import Rotation as Rot
from arc_robot_sdk import Workstation, Pose, DeviceError

# ---- Geometry from the workstation equipment manual ----
CAM_POS = np.array([0.420, 0.000, 1.120], dtype=float)
TILE_TOP_Z = 0.030
TILE_CENTER_Z = 0.015
SLOT_CENTER = (0.445, 0.155)
SLOT_PITCH = 0.074
STANDBY_Q = [0.0, -0.9, 0.0, -2.45, 0.0, 1.55, 0.7853981634]

# Tile print glyphs: seven five-bit rows, top to bottom, MSB left.
PRINT = {
    "A": [14,17,17,31,17,17,17],
    "B": [30,17,17,30,17,17,30],
    "C": [15,16,16,16,16,16,15],
    "D": [30,17,17,17,17,17,30],
    "E": [31,16,16,30,16,16,31],
    "F": [31,16,16,30,16,16,16],
    "G": [15,16,16,23,17,17,15],
    "H": [17,17,17,31,17,17,17],
    "I": [31,4,4,4,4,4,31],
    "J": [31,2,2,2,2,18,12],
    "K": [17,18,20,24,20,18,17],
    "L": [16,16,16,16,16,16,31],
    "M": [17,27,21,21,17,17,17],
    "N": [17,25,25,21,19,19,17],
    "O": [14,17,17,17,17,17,14],
    "P": [30,17,17,30,16,16,16],
    "Q": [14,17,17,17,21,18,13],
    "R": [30,17,17,30,20,18,17],
    "S": [15,16,16,14,1,1,30],
    "T": [31,4,4,4,4,4,4],
    "U": [17,17,17,17,17,17,14],
    "V": [17,17,17,17,10,10,4],
    "W": [17,17,17,21,21,27,17],
    "X": [17,17,10,4,10,17,17],
    "Y": [17,17,10,4,4,4,4],
    "Z": [31,1,2,4,8,16,31],
}
TEMPLATES = {
    k: np.array([[(int(v) >> (4 - j)) & 1 for j in range(5)] for v in rows], dtype=int)
    for k, rows in PRINT.items()
}

Z_HOVER = 0.145
Z_PICK = 0.0152
Z_PLACE = 0.0152


def wrap_angle(a):
    return (a + math.pi) % (2.0 * math.pi) - math.pi


def quaternion_for_yaw(yaw):
    # Tool z points down; tool x points along +x rotated by yaw about +z.
    R = Rot.from_euler("z", yaw).as_matrix() @ np.diag([1.0, -1.0, -1.0])
    q = Rot.from_matrix(R).as_quat()  # x,y,z,w
    return [float(q[3]), float(q[0]), float(q[1]), float(q[2])]


def make_pose(x, y, z, yaw):
    return Pose([float(x), float(y), float(z)], quaternion_for_yaw(yaw))


def wait_motion(motion, timeout=20.0, label=""):
    try:
        state = motion.wait(timeout)
        return state.get("state") == "done"
    except Exception as exc:
        print(f"[motion] {label} failed: {exc}", flush=True)
        return False


def ensure_home(arm):
    try:
        q = arm.get_joint_positions()
        if max(abs(float(a) - float(b)) for a, b in zip(q, STANDBY_Q)) > 0.04:
            m = arm.move_joint(STANDBY_Q, speed=1.0)
            wait_motion(m, 20.0, "home")
            time.sleep(0.08)
    except Exception as exc:
        print(f"[home] {exc}", flush=True)


def open_gripper(gripper):
    try:
        if gripper.get_width() < 0.077:
            m = gripper.move(0.080, speed=0.2)
            wait_motion(m, 5.0, "open")
    except Exception as exc:
        print(f"[gripper open] {exc}", flush=True)


def move_tcp(arm, x, y, z, yaw, speed, label=""):
    try:
        m = arm.move_linear(make_pose(x, y, z, yaw), speed=float(speed))
        return wait_motion(m, 20.0, label)
    except Exception as exc:
        print(f"[move {label}] {exc}", flush=True)
        return False


def read_perception(cell, cam_info):
    cam = cell.camera("overhead")
    # Let one fresh exposure arrive after any motion has stopped.
    time.sleep(0.06)
    frame = cam.read()
    dep = frame.depth
    rgb = frame.rgb
    gray = rgb.mean(axis=2)

    fx = float(cam_info["fx"])
    fy = float(cam_info["fy"])
    cx = float(cam_info["cx"])
    cy = float(cam_info["cy"])

    # Tile tops are at z=0.030 m, i.e. depth ~1.090 m.  The tight band
    # isolates the flat top interior and rejects antialiased edge pixels.
    mask = (dep > 1.0895) & (dep < 1.0905)
    labels, count = ndimage.label(mask)
    tiles = []

    for i in range(1, count + 1):
        ys, xs = np.where(labels == i)
        if len(xs) < 300 or len(xs) > 1400:
            continue
        d = float(np.median(dep[ys, xs]))
        xs_w = CAM_POS[0] + d * (xs.astype(float) - cx) / fx
        ys_w = CAM_POS[1] - d * (ys.astype(float) - cy) / fy
        xc = float(xs_w.mean())
        yc = float(ys_w.mean())
        pts = np.stack([xs_w - xc, ys_w - yc], axis=1)

        def bbox_area(th):
            c = math.cos(th)
            s = math.sin(th)
            u = pts[:, 0] * c + pts[:, 1] * s
            v = -pts[:, 0] * s + pts[:, 1] * c
            return float((u.max() - u.min()) * (v.max() - v.min()))

        grid = np.linspace(-math.pi / 4.0, math.pi / 4.0, 181)
        areas = [bbox_area(float(t)) for t in grid]
        t0 = float(grid[int(np.argmin(areas))])
        res = optimize.minimize_scalar(
            bbox_area, bounds=(t0 - 0.03, t0 + 0.03), method="bounded"
        )
        yaw = float(res.x)

        # Decode the 5x7 glyph in the tile frame (top toward +y).
        vals = np.zeros((7, 5), dtype=float)
        for rr in range(7):
            for cc in range(5):
                lx = (cc - 2) * 0.0056
                ly = (3 - rr) * 0.0056
                wx = xc + lx * math.cos(yaw) - ly * math.sin(yaw)
                wy = yc + lx * math.sin(yaw) + ly * math.cos(yaw)
                u = cx + (wx - CAM_POS[0]) / d * fx
                v = cy - (wy - CAM_POS[1]) / d * fy
                ui = int(round(float(u)))
                vi = int(round(float(v)))
                ui = max(1, min(gray.shape[1] - 2, ui))
                vi = max(1, min(gray.shape[0] - 2, vi))
                vals[rr, cc] = gray[vi - 1 : vi + 2, ui - 1 : ui + 2].mean()

        bits = (vals < 150.0).astype(int)
        best_letter = None
        best_score = 999
        for letter, tpl in TEMPLATES.items():
            score = int((bits != tpl).sum())
            if score < best_score:
                best_score = score
                best_letter = letter

        tiles.append(
            {
                "letter": best_letter,
                "x": xc,
                "y": yc,
                "yaw": yaw,
                "mismatch": best_score,
                "pixels": len(xs),
            }
        )

    print(
        "[perceive] "
        + ", ".join(
            f"{t['letter']}@({t['x']:.3f},{t['y']:.3f},{math.degrees(t['yaw']):.1f}deg,m{t['mismatch']})"
            for t in tiles
        ),
        flush=True,
    )
    return tiles


def place_tile(arm, gripper, tile, target):
    x, y, yaw = tile["x"], tile["y"], tile["yaw"]
    tx, ty = target["x"], target["y"]

    open_gripper(gripper)

    # Move above the tile and align gripper jaws with the tile.
    if not move_tcp(arm, x, y, Z_HOVER, yaw, 0.30, "to-pick-hover"):
        open_gripper(gripper)
        return False
    if not move_tcp(arm, x, y, Z_PICK, yaw, 0.12, "pick-descend"):
        open_gripper(gripper)
        return False

    # Close around the 54 mm tile.  The drives stop on the tile faces.
    try:
        m = gripper.move(0.030, speed=0.15)
        wait_motion(m, 5.0, "close")
        width = float(gripper.get_width())
    except Exception as exc:
        print(f"[close] {exc}", flush=True)
        width = 0.0
    if width < 0.045:
        # Missed the tile; retreat and leave it for the recovery pass.
        open_gripper(gripper)
        move_tcp(arm, x, y, Z_HOVER, yaw, 0.15, "miss-retreat")
        return False

    if not move_tcp(arm, x, y, Z_HOVER, yaw, 0.13, "pick-lift"):
        open_gripper(gripper)
        return False
    try:
        if float(gripper.get_width()) < 0.045:
            open_gripper(gripper)
            return False
    except Exception:
        open_gripper(gripper)
        return False

    # Carry above the bench to the target mark, upright (yaw = 0).
    if not move_tcp(arm, tx, ty, Z_HOVER, 0.0, 0.30, "to-place-hover"):
        open_gripper(gripper)
        return False
    try:
        if float(gripper.get_width()) < 0.045:
            open_gripper(gripper)
            return False
    except Exception:
        open_gripper(gripper)
        return False

    if not move_tcp(arm, tx, ty, Z_PLACE, 0.0, 0.11, "place-descend"):
        open_gripper(gripper)
        return False

    # Release on the table, then retract straight up while open.
    open_gripper(gripper)
    move_tcp(arm, tx, ty, Z_HOVER, 0.0, 0.15, "place-retract")
    return True


def make_targets(word):
    n = len(word)
    targets = []
    for i, ch in enumerate(word):
        x = SLOT_CENTER[0] + (i - (n - 1) / 2.0) * SLOT_PITCH
        targets.append({"letter": ch, "x": x, "y": SLOT_CENTER[1], "index": i})
    return targets


def assign_and_check(tiles, targets, pos_tol=0.0065, yaw_tol=0.100):
    """Greedily associate matching-letter tiles to targets.

    Returns (satisfied_flags, used_tile_indices, assignments).
    """
    pairs = []
    for ti, tg in enumerate(targets):
        for j, t in enumerate(tiles):
            if t["letter"] != tg["letter"]:
                continue
            d = math.hypot(t["x"] - tg["x"], t["y"] - tg["y"])
            ay = abs(wrap_angle(t["yaw"]))
            if d <= pos_tol and ay <= yaw_tol:
                pairs.append((d, j, ti))
    pairs.sort()
    satisfied = [False] * len(targets)
    used = set()
    assign = {}
    for d, j, ti in pairs:
        if not satisfied[ti] and j not in used:
            satisfied[ti] = True
            used.add(j)
            assign[ti] = j
    return satisfied, used, assign


def main():
    job_dir = os.environ.get("ARC_JOB", ".")
    with open(os.path.join(job_dir, "job.json"), "r") as fh:
        job = json.load(fh)
    word = str(job.get("options", {}).get("word", "ARC")).upper()
    job_timeout = float(job.get("timeout_s", 105.0))
    start_time = time.monotonic()

    cell = Workstation.connect(timeout=5.0)
    try:
        arm = cell.arm("arm_01")
        gripper = cell.gripper("gripper_01")
        cam_info = cell.camera("overhead").get_info()
        targets = make_targets(word)

        ensure_home(arm)
        tiles = read_perception(cell, cam_info)

        # If a malformed/occluded first read is missing tiles, try once more.
        if Counter(t["letter"] for t in tiles) != Counter(word):
            time.sleep(0.12)
            tiles2 = read_perception(cell, cam_info)
            if Counter(t["letter"] for t in tiles2) == Counter(word):
                tiles = tiles2

        # Initial placement: one pass over all targets.
        unused = set(range(len(tiles)))
        tasks = []
        for ti, tg in enumerate(targets):
            cand = [j for j in unused if tiles[j]["letter"] == tg["letter"]]
            if not cand:
                continue
            j = min(
                cand,
                key=lambda jj: math.hypot(
                    tiles[jj]["x"] - tg["x"], tiles[jj]["y"] - tg["y"]
                ),
            )
            unused.remove(j)
            tasks.append((tiles[j], tg))

        for tile, target in tasks:
            if time.monotonic() - start_time > job_timeout - 12.0:
                break
            place_tile(arm, gripper, tile, target)

        # Move clear and verify the result from overhead, correcting any miss.
        for attempt in range(6):
            ensure_home(arm)
            tiles_now = read_perception(cell, cam_info)
            satisfied, used, _ = assign_and_check(tiles_now, targets)
            if all(satisfied):
                print("[verify] all marks satisfied", flush=True)
                break
            if time.monotonic() - start_time > job_timeout - 8.0:
                print("[verify] time budget low, stopping corrections", flush=True)
                break

            unsat = [i for i, ok in enumerate(satisfied) if not ok]
            moved = False
            # Prefer moving a stray/wrong-position tile over one already correct.
            for ti in unsat:
                tg = targets[ti]
                cand = [
                    (j, t)
                    for j, t in enumerate(tiles_now)
                    if j not in used and t["letter"] == tg["letter"]
                ]
                if not cand:
                    continue
                cand.sort(
                    key=lambda jt: math.hypot(
                        jt[1]["x"] - tg["x"], jt[1]["y"] - tg["y"]
                    )
                )
                j, t = cand[0]
                print(f"[correct] target {ti} ({tg['letter']}) from tile {j}", flush=True)
                place_tile(arm, gripper, t, tg)
                moved = True
                break
            if not moved:
                print("[correct] no matching tile available", flush=True)
                break

        ensure_home(arm)
        open_gripper(gripper)
        time.sleep(0.10)
        return 0
    finally:
        try:
            cell.close()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
