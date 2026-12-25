"""Archive immutable scene inputs and sampled states, without recording a video."""

import hashlib
import json
import time
from pathlib import Path
from zipfile import ZipFile

import mujoco as mj
import numpy as np

from .devices import Camera

STATE = (
    mj.mjtState.mjSTATE_TIME
    | mj.mjtState.mjSTATE_QPOS
    | mj.mjtState.mjSTATE_QVEL
    | mj.mjtState.mjSTATE_MOCAP_POS
    | mj.mjtState.mjSTATE_MOCAP_QUAT
)
CADENCE = 30


def snapshot(model, data):
    state = np.empty(mj.mj_stateSize(model, STATE), dtype="<f8")
    mj.mj_getState(model, data, state, STATE)
    return state


def restore(model, data, state):
    mj.mj_setState(model, data, state, STATE)
    mj.mj_forward(model, data)


def camera_configs(world):
    return {
        name: {"camera": cam.camera, "width": cam.width, "height": cam.height, "fps": cam.fps}
        for name, cam in world.devices.items()
        if isinstance(cam, Camera)
    }


class Journal:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=False)
        self.events = (root / "events.jsonl").open("x")
        self.stream = None
        self.revision = -1
        self.contacts = {}
        self.telemetry = {
            "calls": 0,
            "rejected_calls": 0,
            "contact_episodes": 0,
            "peak_normal_n": 0.0,
            "peak_pair": [],
            "skipped_exposures": 0,
            "worst_step_lag_ms": 0.0,
            "paused_s": 0.0,
            "physics_faults": 0,
        }

    def event(self, kind, sim_time, **fields):
        # These are observations. Tasks decide independently what constitutes a failure.
        s = self.telemetry
        if kind == "call":
            s["calls"] += 1
            s["rejected_calls"] += int("error" in fields)
        elif kind == "contact_end":
            s["contact_episodes"] += 1
            if fields["peak_n"] > s["peak_normal_n"]:
                s.update(peak_normal_n=fields["peak_n"], peak_pair=fields["geoms"])
        elif kind == "timing":
            s["skipped_exposures"] += fields["skipped"]
            s["worst_step_lag_ms"] = max(s["worst_step_lag_ms"], fields["lag_ms"]["max"])
        elif kind == "maintenance_end":
            s["paused_s"] += fields["seconds"]
        elif kind == "physics_fault":
            s["physics_faults"] += 1
        record = {
            "event": kind,
            "wall_ns": time.time_ns(),
            "t": sim_time,
            "revision": self.revision,
            **fields,
        }
        self.events.write(json.dumps(record, separators=(",", ":"), allow_nan=False) + "\n")

    def segment(self, world):
        path = self.root / f"scene-{world.revision:04d}"
        path.mkdir()
        archive = path / "model.zip"
        with ZipFile(archive, "w") as zf:
            zf.writestr("scene.xml", world.xml)
            for name, b in world.assets.items():
                zf.writestr("assets/" + name, b)
        manifest = {
            "format": 1,
            "mujoco": mj.__version__,
            "state_mask": int(STATE),
            "width": mj.mj_stateSize(world.model, STATE),
            "dtype": "<f8",
            "cameras": camera_configs(world),
            "devices": {k: d.kind for k, d in world.devices.items()},
            "fps": CADENCE,
            "model_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        }
        (path / "manifest.json").write_text(json.dumps(manifest, indent=2))
        stream = (path / "states.f64").open("xb")
        if self.stream:
            self.end_contacts(world.data.time)
            self.stream.close()
        self.stream = stream
        self.revision = world.revision
        self.names = [
            g.name or f"{world.model.body(g.bodyid[0]).name}#{i}"
            for i in range(world.model.ngeom)
            if (g := world.model.geom(i)) is not None
        ]
        self.event("segment", world.data.time, model=manifest["model_sha256"])

    def sample(self, state):
        self.stream.write(state.tobytes())

    def touch(self, model, data):
        """Collapse repeated contact points to geom-pair episodes with normal impulse."""
        t = data.time
        dt = model.opt.timestep
        forces = {}
        if data.ncon:
            contacts = data.contact
            # Elliptic cones store the normal component first. Use MuJoCo for other cones.
            elliptic = model.opt.cone == mj.mjtCone.mjCONE_ELLIPTIC
            for i, ((a, b), address) in enumerate(
                zip(contacts.geom, contacts.efc_address, strict=True)
            ):
                if address < 0:
                    continue
                if elliptic:
                    value = data.efc_force[address]
                else:
                    wrench = np.empty(6)
                    mj.mj_contactForce(model, data, i, wrench)
                    value = wrench[0]
                pair = (a, b) if a < b else (b, a)
                forces[pair] = forces.get(pair, 0.0) + float(value)
        for pair in self.contacts.keys() - forces.keys():
            self._end(pair, t - dt)
        for pair, force in forces.items():
            if pair not in self.contacts:
                self.contacts[pair] = [t - dt, 0.0, 0.0]
                self.event("contact_begin", t - dt, geoms=[self.names[i] for i in pair])
            row = self.contacts[pair]
            row[1] = max(force, row[1])
            row[2] += force * dt

    def _end(self, pair, t):
        start, peak, impulse = self.contacts.pop(pair)
        self.event(
            "contact_end",
            t,
            geoms=[self.names[i] for i in pair],
            start=start,
            peak_n=peak,
            impulse_ns=impulse,
        )

    def end_contacts(self, t):
        for pair in list(self.contacts):
            self._end(pair, t)

    def flush(self):
        self.events.flush()
        if self.stream:
            self.stream.flush()

    def close(self, t):
        self.end_contacts(t)
        self.event("shutdown", t)
        if self.stream:
            self.stream.close()
        self.events.close()
        temp = self.root / "telemetry.tmp"
        temp.write_text(json.dumps({**self.telemetry, "duration_s": t}, allow_nan=False, indent=2))
        temp.replace(self.root / "telemetry.json")


class Replay:
    def __init__(self, path: Path, *, live: bool = False):
        manifest = json.loads((path / "manifest.json").read_text())
        if manifest["format"] != 1 or manifest["state_mask"] != STATE or manifest["dtype"] != "<f8":
            raise ValueError("Unsupported trajectory format")
        archive = path / "model.zip"
        if manifest["model_sha256"] != hashlib.sha256(archive.read_bytes()).hexdigest():
            raise ValueError("Archive integrity error")
        with ZipFile(archive) as zf:
            xml = zf.read("scene.xml").decode()
            assets = {
                n.removeprefix("assets/"): zf.read(n)
                for n in zf.namelist()
                if n.startswith("assets/")
            }
        self.model = mj.MjModel.from_xml_string(xml, assets)
        self.data = mj.MjData(self.model)
        self.cameras = manifest["cameras"]
        self.devices = manifest.get("devices", {})
        width = mj.mj_stateSize(self.model, STATE)
        if manifest["width"] != width:
            raise ValueError("Model state dimension mismatch")
        self.width = width
        self.path = path / "states.f64"
        self.refresh(live=live)

    def refresh(self, *, live=True):
        """Map complete rows only while a running journal flushes its next batch."""
        rows, extra = divmod(self.path.stat().st_size, self.width * 8)
        if not live and (not rows or extra):
            raise ValueError("Missing or truncated state recording")
        if rows == 0:
            self.states = np.empty((0, self.width), dtype="<f8")
        else:
            self.states = np.memmap(self.path, mode="r", dtype="<f8", shape=(rows, self.width))

    def seek(self, index):
        restore(self.model, self.data, self.states[index])
        return self.data
