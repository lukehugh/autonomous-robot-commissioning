"""Real-time runs. No test uses a paid API or requires external network access."""

import json
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from arc import __version__
from arc.benchmark import task_dirs
from arc.benchmark.audit import verify
from arc.runtime.containers import docker, pinned_images
from arc.sim.record import Replay
from arc.viewer.data import Reader

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.docker
def test_image_pin_survives_retagging_and_is_released_on_failure(monkeypatch):
    token = uuid.uuid4()
    source = "arc-pin-test:" + token.hex
    pin = "arc-session-" + token.hex + ":0"
    stage = "image:" + source
    monkeypatch.setattr(uuid, "uuid4", lambda: token)

    def image(tag):
        return docker("image", "inspect", "--format", "{{.Id}}", tag).stdout.strip()

    docker("image", "tag", f"arc-offline:{__version__}", source)
    try:
        with pytest.raises(RuntimeError, match="stop test"):
            with pinned_images({"offline": stage, "second": stage}) as images:
                current = image(source)
                assert images["offline"] == images["second"] == current
                docker("image", "tag", f"arc-agent:{__version__}", source)
                assert image(source) != current
                assert image(pin) == current
                raise RuntimeError("stop test")
        assert docker("image", "inspect", pin, check=False).returncode != 0
    finally:
        docker("image", "rm", "--no-prune", source, check=False)


def arc(*args, ok=True, timeout=160):
    process = subprocess.run(
        [sys.executable, "-m", "arc.cli", *map(str, args)],
        timeout=timeout,
        capture_output=True,
        text=True,
    )
    assert process.returncode == (0 if ok else 1), process.stdout + process.stderr
    return process


@pytest.mark.render
def test_all_references_concurrently(tmp_path):
    def run(directory):
        name = directory.name
        root = tmp_path / name
        trial = root / "trial-001"
        try:
            arc("demo", name, "--out", root, "--seed", 7)
        except AssertionError as error:
            # The CLI reports the verdict. The bundled controller logs its traceback here.
            output = trial / "production.log"
            if output.is_file():
                error.add_note(output.read_text(errors="replace")[-2000:])
            raise
        assert verify(root)
        scene = trial / "world" / "scene-0000"
        score = json.loads((trial / "score.json").read_text())
        assert score["passed"] and score["checks"]["inspection"]
        log = Replay(scene)
        assert len(log.states) > 100
        assert np.all(np.diff(log.states[:, 0]) > 0)
        assert "overhead" in log.cameras
        assert not list(root.rglob("*.mp4"))
        return root

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(run, task_dirs()))
    arc("export", *results, "-o", tmp_path / "all.html")
    target = tmp_path / "spell-it"
    arc("frame", target, "--time", 0.2, "--out", tmp_path / "exposure")
    rgb = Image.open(tmp_path / "exposure" / "rgb.png")
    depth = np.load(tmp_path / "exposure" / "depth.npy")
    assert rgb.size == (640, 480)
    assert depth.shape == (480, 640)
    assert np.any(abs(depth - 1.09) < 0.001)


@pytest.mark.docker
def test_replace_arm_then_close_roles_before_production(tmp_path):
    root = tmp_path / "gantry"
    arc(
        "run",
        "pick-and-place",
        "--engineer",
        ROOT / "examples/gantry/engineer",
        "--proxy",
        ROOT / "examples/gantry/proxy",
        "--test-seed",
        200,
        "--trials",
        2,
        "--out",
        root,
        "--seconds",
        60,
    )
    result = json.loads((root / "result.json").read_text())
    assert result["requests"] == 1 and result["accepted"] == 2
    assert result["service"]["spent_usd"] == 198
    assert result["model"] == {} and not (root / "private").exists()
    assert verify(root)
    view = Reader(root).poll()
    dev, one, two = view["clips"]
    assert len(dev["scenes"]) == 2
    assert any(e[2] == "Handoff" for e in dev["actions"])
    for clip in (one, two):
        model = clip["scenes"][0]["model"]
        assert "arm_01" not in model["devices"] and "set_y" in model["devices"]
        assert "link0" not in model["bodies"]
    for name, reason in [
        ("delivery/program/main.py", "Delivered program"),
        ("installed/station.py", "Installed station"),
    ]:
        file = root / name
        data = file.read_bytes()
        file.write_bytes(data + b"\n")
        with pytest.raises(ValueError, match=reason):
            verify(root)
        file.write_bytes(data)
    plan = root / "production.json"
    altered = json.loads(plan.read_text())
    altered["seed"] += 1
    plan.write_text(json.dumps(altered))
    with pytest.raises(ValueError, match="input differs"):
        verify(root)


@pytest.mark.docker
def test_production_isolation_and_grading_an_empty_delivery(tmp_path):
    program = tmp_path / "program"
    program.mkdir()
    (program / "main.py").write_text("""
import importlib.util, os, pathlib
from arc_robot_sdk import Workstation
assert not any(os.getenv(k) for k in ("ARC_BRIDGE","DEEPSEEK_API_KEY","ARC_DEEPSEEK_KEY_FILE"))
for p in ("/bridge","/results","/brief","/var/run/docker.sock","/opt/client","/opt/src/arc"):
    assert not pathlib.Path(p).exists()
assert importlib.util.find_spec("mujoco") is None
assert importlib.util.find_spec("arc") is None
assert os.getuid()==10001
assert not any(line.split()[1]=="00000000" for line in open('/proc/net/route').read().splitlines()[1:])
with Workstation.connect() as station:
    assert "overhead" in station.list_devices()
print("isolated")
""")
    run = tmp_path / "offline"
    arc("evaluate", "pick-and-place", program, "--trials", 1, "--out", run, ok=False)
    assert verify(run)
    record = run / "trial-001"
    assert "isolated" in (record / "production.log").read_text()
    score = json.loads((record / "score.json").read_text())
    assert score["checks"]["program"] and not score["passed"] and not score["checks"]["released"]
    with (record / "world" / "events.jsonl").open("a") as f:
        f.write("\n")
    with pytest.raises(ValueError, match="checksum"):
        verify(run)


@pytest.mark.docker
def test_departing_engineer_closes_a_pending_human_request(tmp_path):
    engineer = tmp_path / "engineer"
    engineer.mkdir()
    (engineer / "main.py").write_text("""
import subprocess, time
subprocess.run(["commission", "help-request", "--message", "Please check the drawing.",
                "--background"], check=True)
time.sleep(2)
""")
    root = tmp_path / "unfinished"
    arc(
        "run",
        "pick-and-place",
        "--engineer",
        engineer,
        "--proxy",
        "human",
        "--out",
        root,
        "--seconds",
        90,
        "--proxy-seconds",
        60,
        timeout=40,
        ok=False,
    )
    result = json.loads((root / "result.json").read_text())
    status = json.loads((root / "assistance/001/status.json").read_text())
    assert not result["passed"] and result["trials"] == 0 and result["requests"] == 1
    assert status["reason"] == "shift_ended"
    assert not (root / "handoff.json").exists()
    assert not (root / "production.json").exists()
    assert result["service"]["spent_usd"] == 0
    with pytest.raises(ValueError, match="No handoff"):
        verify(root)


@pytest.mark.render
@pytest.mark.parametrize("name", ["overhead", "wrist"])
def test_recreate_a_live_exposure_from_the_trajectory(tmp_path, world, name):
    """The original RGB-D stream is absent from the journal. Reconstruct a moving view."""
    from arc_robot_sdk import Workstation

    from arc.sim.server import Server

    folder = tmp_path / "trial-001" / "world"
    server = Server(world, address="tcp://127.0.0.1:*", log=folder)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(server.run)
        try:
            address = server.endpoint.bound.result(timeout=15)
            with Workstation.connect(address) as cell:
                arm = cell.arm("arm_01")
                camera = cell.camera(name)
                before = camera.read()
                arm.move_joint([0.6, *arm.get_joint_positions()[1:]], speed=0.5)
                frame = camera.read()
                deadline = time.monotonic() + 5
                while frame.timestamp < before.timestamp + 0.2:
                    assert time.monotonic() < deadline, "Station stopped producing exposures"
                    time.sleep(0.02)
                    frame = camera.read()
                assert arm.is_moving()
        finally:
            server.stop = True
            future.result(timeout=5)
    output = tmp_path / name
    arc("frame", tmp_path, "--camera", name, "--time", frame.timestamp, "--out", output)
    metadata = json.loads((output / "frame.json").read_text())
    assert metadata["sequence"] == frame.sequence
    assert metadata["timestamp"] == frame.timestamp
    rgb = np.asarray(Image.open(output / "rgb.png"))
    depth = np.load(output / "depth.npy", allow_pickle=False)
    np.testing.assert_array_equal(rgb, frame.rgb)
    np.testing.assert_array_equal(depth, frame.depth)
