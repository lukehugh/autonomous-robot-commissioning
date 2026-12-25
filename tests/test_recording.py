"""A viewer may arrive in the middle of a write. A final inspector needs every sample."""

import base64
import json

import numpy as np
import pytest

from arc.benchmark import Trial, load_task
from arc.benchmark.experiment import create, summarize
from arc.sim.record import Journal, Replay, snapshot
from arc.viewer import export
from arc.viewer.data import Reader, action


def test_partial_gripper_target_does_not_imply_an_opening_direction():
    request = {"event": "call", "device": "gripper_01", "method": "move"}
    assert action({**request, "params": {"width": 0.035}}) == [
        "grip",
        "Set gripper width",
        "35 mm target",
    ]
    assert action({**request, "params": {"width": 0}})[1] == "Close gripper"


def test_incremental_view_is_repeatable_and_omits_private_material(tmp_path, world):
    root = create(load_task("pick-and-place"), "run", tmp_path / "cell")
    reader = Reader(root)
    assert reader.poll()["clips"] == []
    with pytest.raises(ValueError, match="frame"):
        export(root, tmp_path / "empty.html")
    log = root / "development" / "world"
    journal = Journal(log)
    journal.segment(world)
    assert reader.poll()["clips"][0]["scenes"] == []
    journal.sample(snapshot(world.model, world.data))
    journal.event(
        "call",
        0,
        device="overhead",
        method="read",
        result={"width": 640, "opaque": "private-string"},
    )
    journal.flush()
    first = reader.poll()["clips"][0]
    assert first["actions"] == [[0, "camera", "Camera read", "overhead"]]
    (scene,) = first["scenes"]
    assert scene["model"]["devices"]["overhead"] == "camera"
    cursor = {"development": 1, scene["id"]: 1}
    empty = reader.poll(cursor)["clips"][0]
    assert not empty["actions"] and not empty["scenes"] and not empty["ended"]
    for _ in range(17):
        world.step()
    t = world.data.time
    journal.sample(snapshot(world.model, world.data))
    journal.event("call", t, device="arm_01", method="stop", error="not_running")
    journal.event("maintenance_end", t, seconds=0.25, accepted=False, reason="private-string")
    journal.event("timing", t, skipped=2, lag_ms={"max": 1.2})
    journal.event("contact_end", t, geoms=["bench", "cube"], peak_n=5.1)
    journal.close(t)
    (root / "private").mkdir()
    (root / "private" / "secret.txt").write_text("private-string")
    summarize(root, [], model={"metadata": "private-string"})
    view = reader.poll(cursor)
    (update,) = view["clips"]
    (part,) = update["scenes"]
    assert part["start"] == 1 and "model" not in part and update["ended"]
    assert np.frombuffer(base64.b64decode(part["frames"]), dtype="<f4")[0] == pytest.approx(t)
    assert update["telemetry"] == {
        "calls": 2,
        "rejected_calls": 1,
        "contact_episodes": 1,
        "peak_normal_n": 5.1,
        "peak_pair": ["bench", "cube"],
        "skipped_exposures": 2,
        "worst_step_lag_ms": 1.2,
        "paused_s": 0.25,
        "physics_faults": 0,
        "duration_s": t,
    }
    # A new browser has no cursor and must see the complete replay again.
    full = reader.poll()
    assert full == Reader(root).poll()
    assert "private-string" not in json.dumps(full)
    assert len(full["clips"][0]["actions"]) == 3
    assert reader.poll(cursor) == view
    export(root, tmp_path / "cell.html")
    with pytest.raises(FileExistsError):
        export(root, tmp_path / "cell.html")


def test_live_partial_row_and_closed_archive_integrity(tmp_path, world):
    journal = Journal(tmp_path / "world")
    journal.segment(world)
    journal.sample(snapshot(world.model, world.data))
    journal.close(0)
    scene = journal.root / "scene-0000"
    with (scene / "states.f64").open("ab") as f:
        f.write(b"abc")
    assert len(Replay(scene, live=True).states) == 1
    with pytest.raises(ValueError, match="truncated"):
        Replay(scene)
    with (scene / "model.zip").open("ab") as f:
        f.write(b"!")
    with pytest.raises(ValueError, match="integrity"):
        Replay(scene, live=True)


@pytest.mark.parametrize(
    "bad", ["nonfinite", "missing", "duplicate", "late", "fault", "interrupted", "no_end"]
)
def test_incomplete_recording_cannot_be_accepted(tmp_path, world, bad):
    journal = Journal(tmp_path / "world")
    journal.segment(world)
    state = snapshot(world.model, world.data)
    for i in range(40):
        state[0] = i / 30
        if i == 10 and bad == "missing":
            continue
        if i == 10 and bad == "duplicate":
            state[0] = 9 / 30
        if i == 10 and bad == "nonfinite":
            state[2] = np.nan
        if i == 0 and bad == "late":
            continue
        if i == 7 and bad != "no_end":
            journal.event("finish", float(state[0]))
        journal.sample(state)
    if bad == "fault":
        journal.event("physics_fault", float(state[0]))
    journal.close(float(state[0]) + int(bad == "interrupted"))
    with pytest.raises(ValueError):
        Trial(journal.root)
