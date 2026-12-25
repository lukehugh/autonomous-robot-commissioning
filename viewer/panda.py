"""Rebuild the optional detailed viewer meshes from the pinned Menagerie revision.

Run with uv run viewer/panda.py. No download is needed to view or export a run.
"""

import base64
import gzip
import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen
from xml.etree import ElementTree as ET

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
EQUIPMENT = ROOT / "src/arc/playground/equipment"
REV = (EQUIPMENT / "REVISION").read_text().strip()
BASE = (
    f"https://raw.githubusercontent.com/google-deepmind/mujoco_menagerie/{REV}/franka_emika_panda"
)
CACHE = ROOT / ".local/mj"


def get(name):
    dest = CACHE / name
    if not dest.is_file():
        dest.parent.mkdir(parents=True, exist_ok=True)
        for i in range(5):
            try:
                with urlopen(f"{BASE}/{name}", timeout=35) as stream:
                    blob = stream.read()
                dest.write_bytes(blob)
                break
            except OSError:
                if i == 4:
                    raise
                time.sleep(i + 1)
    return dest


def fetch():
    xml = get("panda.xml").read_bytes()
    digest = hashlib.sha1(b"blob " + str(len(xml)).encode() + b"\0" + xml).hexdigest()
    if digest != "9592be16b71b25b3591d4dc8aadc6343ede3b38b":
        raise ValueError("Upstream XML differs from pinned source")
    scene = ET.fromstring(xml)
    names = {g.attrib["mesh"] for g in scene.findall(".//geom[@class='visual']")}
    with ThreadPoolExecutor(5) as threads:
        paths = list(threads.map(get, [f"assets/{name}.obj" for name in sorted(names)]))
    print(f"Loaded {len(paths)} meshes ({sum(p.stat().st_size for p in paths) / 1e6:.1f} MB)")
    return scene


def mesh(name):
    """Weld duplicate corners, smoothing within a 38 degree crease angle."""
    lines = (CACHE / "assets" / f"{name}.obj").read_text().splitlines()
    vertices = np.array([line.split()[1:4] for line in lines if line.startswith("v ")], float)
    faces = np.array(
        [
            [int(x.split("/")[0]) - 1 for x in line.split()[1:]]
            for line in lines
            if line.startswith("f ")
        ]
    )
    a, b, c = vertices[faces].transpose(1, 0, 2)
    normals = np.cross(b - a, c - a)
    normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-14)
    corners = {}
    positions, sums, indices = [], [], []
    scale = 60000
    xyz = np.rint(vertices * scale).astype(int)
    assert np.abs(xyz).max() < 32768
    limit = np.cos(np.deg2rad(38))
    for face, normal in zip(faces, normals, strict=True):
        for point in xyz[face]:
            at = corners.setdefault(tuple(point), [])
            for reference, index in at:
                if normal @ reference > limit:
                    sums[index] += normal
                    break
            else:
                index = len(positions)
                positions.append(point)
                sums.append(normal.copy())
                at.append((normal, index))
            indices.append(index)
    assert len(positions) < 65536
    averages = sums / np.maximum(np.linalg.norm(sums, axis=1, keepdims=True), 1e-14)
    return {
        "position": encode(positions, "<i2"),
        "scale": scale,
        "normal": encode(np.rint(averages * 127), "i1"),
        "index": encode(indices, "<u2"),
    }


def encode(data, dtype):
    return base64.b64encode(np.asarray(data, dtype=dtype).tobytes()).decode()


def build(scene):
    bodies = {}
    for body in scene.findall(".//worldbody//body"):
        name = body.get("name")
        if name.endswith("finger"):
            continue  # Display the actual ARC jaw geometry.
        bodies[name] = [
            {"material": g.get("material"), **mesh(g.get("mesh"))}
            for g in body.findall("geom[@class='visual']")
        ]
    path = ROOT / "src/arc/viewer/static/panda.json.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(json.dumps(bodies, separators=(",", ":")).encode(), mtime=0))
    print(f"Wrote {path.name} ({path.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    build(fetch())
