"""Project a private run into a public, read-only stream of poses and event summaries."""

import base64
import json
from pathlib import Path

import mujoco as mj
import numpy as np

from arc.sim.record import STATE, Replay

from .agent import Conversation, recorded_usd


def rounded(a):
    return np.round(a.astype(float), 7).tolist()


def read(path: Path):
    return json.loads(path.read_bytes()) if path.is_file() else None


def describe(log: Replay):
    """Send local geometry once per revision. The browser never needs a physics engine."""
    m = log.model
    geoms, meshes = [], {}
    for i in range(m.ngeom):
        g = m.geom(i)
        color = m.mat_rgba[g.matid[0]] if g.matid[0] >= 0 else g.rgba
        if color[3] <= 0:
            continue
        geom = {
            "name": g.name,
            "body": int(g.bodyid[0]),
            "type": mj.mjtGeom(g.type[0]).name.removeprefix("mjGEOM_").lower(),
            "size": rounded(g.size),
            "pos": rounded(g.pos),
            "quat": rounded(g.quat),
            "rgba": rounded(color),
        }
        if geom["type"] == "mesh":
            mesh = m.mesh(g.dataid[0])
            name = mesh.name or f"mesh{g.dataid[0]}"
            geom["mesh"] = name
            if name not in meshes:
                start, offset = mesh.vertadr[0], mesh.faceadr[0]
                meshes[name] = {
                    "v": rounded(m.mesh_vert[start : start + mesh.vertnum[0]].ravel()),
                    "f": m.mesh_face[offset : offset + mesh.facenum[0]].ravel().tolist(),
                }
        geoms.append(geom)
    cameras = []
    for i in range(m.ncam):
        cam = m.camera(i)
        cameras.append(
            {
                "body": int(cam.bodyid[0]),
                "name": cam.name,
                "fov": float(cam.fovy[0]),
                "pos": rounded(cam.pos),
                "quat": rounded(cam.quat),
            }
        )
    sites = {
        s.name: {"body": int(s.bodyid[0]), "pos": rounded(s.pos)}
        for i in range(m.nsite)
        if (s := m.site(i)).name
    }
    return {
        "bodies": [m.body(i).name for i in range(m.nbody)],
        "geoms": geoms,
        "meshes": meshes,
        "joints": [m.joint(i).name for i in short_joints(m)],
        "sites": sites,
        "devices": log.devices,
        "cameras": cameras,
    }


def short_joints(m):
    return np.flatnonzero(m.jnt_type >= int(mj.mjtJoint.mjJNT_SLIDE))


def pack(log: Replay, start: int):
    """Each row is time, rigid transforms (excluding world) and scalar joint positions."""
    m, d = log.model, log.data
    indices = m.jnt_qposadr[short_joints(m)]
    rows = log.states[start:]
    width = 7 * (m.nbody - 1)
    out = np.empty((len(rows), 1 + width + len(indices)), dtype="<f4")
    for row, state in zip(out, rows, strict=True):
        mj.mj_setState(m, d, state, STATE)
        mj.mj_kinematics(m, d)
        row[0] = d.time
        bodies = row[1 : 1 + width].reshape(-1, 7)
        bodies[:, :3] = d.xpos[1:]
        bodies[:, 3:] = d.xquat[1:]
        row[1 + width :] = d.qpos[indices]
    return base64.b64encode(out).decode()


def action(e):
    """Deliberately omit source, reasoning, screenshots, messages and tool arguments."""
    kind = e["event"]
    if kind == "call":
        device, method = e["device"], e["method"]
        if "error" in e:
            return ["error", "Device rejected call", device + " / " + e["error"]]
        if method == "read" and isinstance(e.get("result"), dict) and "width" in e["result"]:
            return ["camera", "Camera read", device]
        if method == "move":
            width = e["params"].get("width", 0) * 1000
            return [
                "grip",
                "Close gripper" if width == 0 else "Set gripper width",
                f"{width:.0f} mm target",
            ]
        if method == "move_linear":
            xyz = e["params"].get("position", [])
            return ["move", "Linear move", "  ".join(f"{x * 1000:.0f}" for x in xyz) + " mm"]
        if method == "set_control":
            return ["drive", "Drive update", device]
        if method in {"move_joint", "servo_joint", "stop"}:
            return ["move", method.replace("_", " ").capitalize(), device]
    if kind == "light":
        return ["signal", "New light", f"Button {e['key'] + 1}"]
    if kind == "press":
        return [
            "hit" if e["correct"] else "error",
            "Hit" if e["correct"] else "Miss",
            f"{e['streak']} / 5 in sequence",
        ]
    if kind == "trigger":
        return [
            "hit" if e["ready"] else "error",
            "Relay triggered" if e["ready"] else "Ends displaced",
            "Inspection",
        ]
    if kind == "contact_begin" and all(s.startswith("domino") for s in e["geoms"]):
        return [
            "impact",
            "Domino contact",
            " → ".join(s.removeprefix("domino") for s in e["geoms"]),
        ]
    if kind == "finish":
        return ["finish", "Program exited", "Inspection starts"]
    if kind == "maintenance_begin":
        return ["change", "Maintenance", "Clock paused"]
    if kind == "maintenance_end":
        return [
            "change",
            "Station revised" if e["accepted"] else "Change rejected",
            f"Revision {e['revision']}",
        ]
    if kind == "physics_fault":
        return ["error", "Physics fault", "Clock interrupted"]
    if kind == "activity":
        # Only trusted runner-generated labels are written here.
        return [e["kind"], e["label"], e["detail"]]
    return None


class Feed:
    def __init__(self, root):
        self.root = root
        self.offsets = {}
        self.actions = []
        self.recent = {}
        self.ended = False

    def poll(self, conversation=None):
        for name in ("events.jsonl", "activity.jsonl"):
            if not (self.root / name).is_file():
                continue
            with (self.root / name).open("rb") as f:
                f.seek(self.offsets.get(name, 0))
                while (line := f.readline()).endswith(b"\n"):
                    e = json.loads(line)
                    if conversation and name == "events.jsonl":
                        conversation.clock(e)
                    if e["event"] == "shutdown":
                        self.ended = True
                    item = action(e)
                    if item:
                        key = tuple(item)
                        # Coalesce a fast control or polling loop in the UI only.
                        if key in self.recent and e["t"] - self.recent[key] < 0.4:
                            continue
                        self.recent[key] = e["t"]
                        self.actions.append([round(e["t"], 3), *item])
                self.offsets[name] = f.tell() - len(line)


class Reader:
    """A single reader serves both batch export and incremental HTTP clients."""

    def __init__(self, root: Path, *, include_agent=False, include_thinking=False):
        self.root = root
        self.meta = read(root / "session.json")
        if not self.meta or self.meta["format"] != 1:
            raise ValueError(f"Expected an ARC run directory at {root}")
        self.feeds = {}
        self.logs = {}
        self.conversation = (
            Conversation(root, include_thinking=include_thinking)
            if include_agent and self.meta["mode"] == "run"
            else None
        )

    def poll(self, cursor=None):
        cursor = cursor or {}
        clips = []
        for folder in [self.root / "development", *sorted(self.root.glob("trial-*"))]:
            world = folder / "world"
            if not world.is_dir():
                continue
            cid = folder.name
            feed = self.feeds.setdefault(cid, Feed(world))
            conversation = self.conversation if cid == "development" else None
            feed.poll(conversation)
            clip = {
                "id": cid,
                "score": read(folder / "score.json"),
                "ended": feed.ended,
                "telemetry": read(world / "telemetry.json"),
                "actions": feed.actions[cursor.get(cid, 0) :],
                "scenes": [],
            }
            if conversation:
                clip["agent"] = conversation.poll(cursor.get("agent", 0))
            for path in sorted(world.glob("scene-*")):
                if not (path / "states.f64").is_file():
                    continue
                key = cid + "/" + path.name
                if key not in self.logs:
                    self.logs[key] = Replay(path, live=True)
                log = self.logs[key]
                log.refresh()
                count = cursor.get(key, 0)
                if count >= len(log.states):
                    continue
                scene = {"id": key, "start": count, "frames": pack(log, count)}
                if not count:
                    scene["model"] = describe(log)
                clip["scenes"].append(scene)
            clips.append(clip)
        result = read(self.root / "result.json")
        summary = None
        if result:
            summary = {
                k: result[k]
                for k in ("passed", "trials", "accepted", "requests", "development_s")
                if k in result
            }
            if "service" in result:
                summary["service_usd"] = recorded_usd(result["service"], "spent")
            model = result.get("model")
            if isinstance(model, dict) and type(model.get("calls")) is int:
                summary["model_calls"] = model["calls"]
                if any(type(model.get(k)) in (int, float) for k in ("ceiling_usd", "ceiling_cny")):
                    summary["model_ceiling_usd"] = recorded_usd(model, "ceiling")
        return {
            **self.meta,
            "order": (self.root / "job" / "order.md").read_text(),
            "clips": clips,
            "result": summary,
        }
