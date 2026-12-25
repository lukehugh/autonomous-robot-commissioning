"""Physical acceptance is testable without a display, network, agent or clock."""

import runpy
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import numpy as np
import pytest

from arc.benchmark import Trial, Verdict, load_task, task_dirs
from arc.benchmark.experiment import assess
from arc.playground.equipment.station import blueprint
from arc.sim.blueprint import parse_equipment
from arc.sim.maintenance import Maintenance
from arc.sim.record import Journal, snapshot

EMPTY = {"blueprint": "<mujoco><asset/><worldbody/><actuator/><sensor/></mujoco>"}


@pytest.mark.parametrize("name", ["inspection", "program", "deadline"])
def test_runner_cannot_overwrite_a_physical_failure(name, tmp_path):
    task = load_task("pick-and-place")
    record(tmp_path / "world", task, task.build(1, {}))
    task.score = lambda trial: Verdict({name: False})
    with pytest.raises(ValueError, match=f"reserves the name '{name}'"):
        assess(task, tmp_path, {"exit": 0, "timeout": False, "elapsed_s": 1.0})


@pytest.mark.parametrize("value", ["False", 0, 1, 0.2, None, [False], np.array([True])])
def test_invalid_physical_checks_do_not_become_truthy(value):
    with pytest.raises(ValueError, match="boolean"):
        Verdict({"released": value}).as_dict()


def test_numpy_and_python_booleans_give_plain_json():
    result = Verdict({"centred": np.bool_(True), "released": False}).as_dict()
    assert result["passed"] is False
    assert result["checks"]["centred"] is True
    assert result["checks"]["released"] is False


@pytest.mark.parametrize("checks", [{}, {" ": True}, {0: False}, []])
def test_physical_checks_require_names(checks):
    with pytest.raises(ValueError, match="Invalid task verdict"):
        Verdict(checks).as_dict()


@pytest.mark.parametrize("metrics", [[], {"m": float("nan")}, {"m": object()}])
def test_metrics_must_be_json_objects(metrics):
    with pytest.raises(ValueError, match="Invalid task verdict"):
        Verdict({"released": True}, metrics).as_dict()


def record(root, task, world, control=None):
    journal = Journal(root)
    journal.segment(world)
    dt = world.model.opt.timestep
    before = 300
    for i in range(before + round(task.observe / dt)):
        if i < before and control:
            control(world, i)
        if i == before:
            journal.event("finish", world.data.time)
            task.finish(world)
        world.step()
        for event, t, fields in world.events:
            journal.event(event, t, **fields)
        world.events.clear()
        journal.touch(world.model, world.data)
        if i % 15 == 0:
            journal.sample(snapshot(world.model, world.data))
    journal.close(world.data.time)
    return Trial(root)


@pytest.mark.parametrize("name", [d.name for d in task_dirs()])
def test_noop_fails_and_public_inputs_stay_fixed(name, tmp_path):
    task = load_task(name)
    world = task.build(3, {})
    assert world.data.ncon == 0 and world.model.opt.timestep == 0.002
    assert not world.data.warning.number.any()
    assert set(world.devices) == {"arm_01", "gripper_01", "wrist", "overhead"}
    assert np.all(world.model.body_mass[1:][world.model.body_dofnum[1:] > 0] > 0)
    tcp = world.devices["arm_01"].get_tcp_pose()
    np.testing.assert_allclose(tcp["position"], [0.274, 0, 0.474], atol=0.0002)
    np.testing.assert_allclose(np.abs(tcp["quaternion"]), [0, 1, 0, 0], atol=1e-6)
    task.brief(tmp_path / "brief")
    assert not (tmp_path / "brief" / "task.py").exists()
    assert not (tmp_path / "brief" / "reference").exists()
    trial = record(tmp_path / "trial", task, world)
    assert not task.score(trial).as_dict()["passed"]
    assert trial.log.seek(-1).time > task.observe


def test_pick_accepts_no_robot_but_rejects_an_off_centre_delivery(tmp_path):
    task = load_task("pick-and-place")
    for dx, passed in ((0.0, True), (0.020, False)):
        w = task.build(4, EMPTY)
        assert not w.devices
        w.data.joint("order_cube").qpos[:3] = [0.48 + dx, 0.19, 0.0261]
        verdict = task.score(record(tmp_path / str(dx), task, w)).as_dict()
        assert verdict["passed"] is passed
        assert verdict["checks"]["released"]


@pytest.mark.parametrize(
    ("permutation", "yaw", "passed"),
    [([0, 2, 1, 3], 0, True), ([1, 0, 2, 3], 0, False), ([0, 1, 2, 3], 0.21, False)],
)
def test_spelling_is_physical_and_duplicate_copies_interchangeable(
    tmp_path, permutation, yaw, passed
):
    task = load_task("spell-it", {"word": "LOOP"})
    w = task.build(1, EMPTY)
    for idx, slot in enumerate(permutation):
        w.data.joint(f"order_tile{idx}").qpos[:] = [
            *task.targets[slot],
            0.0151,
            np.cos(yaw / 2),
            0,
            0,
            np.sin(yaw / 2),
        ]
    trial = record(tmp_path / "trial", task, w)
    assert task.score(trial).as_dict()["passed"] is passed


@pytest.mark.parametrize("word", ["", "A", "WAYTOOLONG", "T2", "a b", "X/"])
def test_invalid_orders(word):
    with pytest.raises(ValueError):
        load_task("spell-it", {"word": word})


def test_light_chase_ignores_exposures_from_before_the_arm_returned():
    script = load_task("light-chase").root / "reference" / "main.py"
    active = runpy.run_path(str(script))["active"]
    rgb = np.zeros((10, 20, 3), dtype=np.uint8)
    rgb[:, 10:] = [0, 255, 210]
    depth = np.ones((10, 20))
    stale = SimpleNamespace(timestamp=1.0, rgb=rgb[:, ::-1], depth=depth)
    current = SimpleNamespace(timestamp=2.0, rgb=rgb, depth=depth)
    frames = iter([stale, stale, current])
    camera = SimpleNamespace(
        read=lambda: next(frames),
        get_info=lambda: {"cx": 9.5, "cy": 4.5, "fx": 100, "fy": 100},
    )
    assert active(camera, ready_at=2.0) == pytest.approx([0.47, 0])


@pytest.mark.parametrize("chord", [False, True])
def test_spring_loaded_contact_cycles(tmp_path, chord):
    task = load_task("light-chase")
    w = task.build(0, EMPTY)

    def control(world, index):
        panel = world.systems["panel"]
        world.data.qfrc_applied[:] = 0
        if index % 60 < 25:
            if chord:
                world.data.qfrc_applied[:] = 4
            else:
                world.data.qfrc_applied[panel.active] = 4

    trial = record(tmp_path / "trial", task, w, control)
    result = task.score(trial).as_dict()
    assert result["passed"] is not chord
    assert result["metrics"]["incorrect"] == (5 if chord else 0)
    hits = [e for e in trial.events if e["event"] == "press"]
    assert len(hits) == 5 and all(
        a["key"] != b["key"] for a, b in zip(hits, hits[1:], strict=False)
    )


@pytest.mark.parametrize("early", [True, False])
def test_domino_trigger_and_real_impact_path(early, tmp_path):
    task = load_task("domino-relay")
    w = task.build(3, EMPTY)
    for i in range(9):
        w.data.joint(f"order_domino{i}").qpos[:2] = [0.284 + i * 0.041, 0.14]
    if early:
        w.data.joint("order_domino8").qpos[:] = [0.65, 0.14, 0.0061, 2**-0.5, 0, 2**-0.5, 0]
    trial = record(tmp_path / "trial", task, w)
    verdict = task.score(trial).as_dict()
    assert verdict["passed"] is not early
    if not early:
        assert 0 < verdict["metrics"]["relay_s"] < task.observe
        trial.events = [e for e in trial.events if e["event"] != "contact_end"]
        assert not task.score(trial).as_dict()["passed"]


def test_reconfiguration_preserves_a_live_part_and_interrupts_motion(world):
    task = load_task("pick-and-place")
    motion = world.devices["arm_01"].move_joint([0.7, -0.9, 0, -2.45, 0, 1.55, 0.8])
    for _ in range(50):
        world.step()
    maintenance = Maintenance(task, 1, {})
    original = ET.tostring(blueprint(), encoding="unicode")
    new, _ = maintenance.prepare(world, {"blueprint": original})
    np.testing.assert_array_equal(new.data.qpos, world.data.qpos)
    assert new.devices["arm_01"].motion_status(motion)["state"] == "interrupted"
    assert world.devices["arm_01"].motion_status(motion)["state"] == "running"
    removed, _ = maintenance.prepare(new, EMPTY)
    assert not removed.devices and removed.revision == 2
    assert removed.data.time == world.data.time
    np.testing.assert_array_equal(
        removed.data.joint("order_cube").qpos, world.data.joint("order_cube").qpos
    )


def test_editable_instrument_mount_and_private_order_boundary(world):
    task = load_task("pick-and-place")
    design = blueprint()
    b = ET.SubElement(design.find("worldbody"), "body", name="fixture", pos=".7 0 .08")
    ET.SubElement(b, "joint", type="slide", name="slide", range="0 .02")
    ET.SubElement(b, "geom", type="box", size=".01 .02 .03")
    ET.SubElement(design.find("actuator"), "motor", joint="slide", name="power", ctrlrange="-1 1")
    ET.SubElement(design.find("sensor"), "jointpos", joint="slide", name="encoder")
    edited, _ = Maintenance(task, 1, {}).prepare(
        world, {"blueprint": ET.tostring(design, encoding="unicode")}
    )
    edited.call("power", "set_control", {"value": 0.25})
    assert edited.call("encoder", "read", {}) == [0]
    assert edited.data.actuator("power").ctrl[0] == 0.25
    b.set("pos", "0.70 0 0")
    with pytest.raises(ValueError, match="intersects"):
        Maintenance(task, 1, {}).prepare(
            world, {"blueprint": ET.tostring(design, encoding="unicode")}
        )
    assert world.revision == 0


@pytest.mark.parametrize(
    "section,node",
    [
        ("worldbody", '<body mocap="true"/>'),
        ("worldbody", '<camera name="hidden" target="cube"/>'),
        ("worldbody", '<geom type="plane"/>'),
        ("worldbody", '<geom name="order_cube"/>'),
        ("worldbody", '<include file="other.xml"/>'),
        ("asset", '<mesh file="/external.stl"/>'),
        ("actuator", '<motor joint="order_cube"/>'),
        ("sensor", '<jointpos joint="order_cube"/>'),
        ("sensor", '<framepos objname="cube"/>'),
    ],
)
def test_installation_is_data_only(section, node):
    xml = EMPTY["blueprint"].replace(f"<{section}/>", f"<{section}>{node}</{section}>")
    with pytest.raises(ValueError):
        parse_equipment(xml)


def test_relay_follows_both_ends_of_a_rigid_linkage_only_after_impact():
    from runpy import run_path
    from types import SimpleNamespace

    task = load_task("domino-relay")
    arrival = run_path(str(task.root / "task.py"))["arrival"]
    bridge = """
    <mujoco><asset/><actuator/><sensor/><worldbody>
        <body name="lever" pos=".4 -.3 .1">
            <joint name="hinge" type="hinge" axis="0 1 0"/>
            <geom name="input_end" pos=".1 0 0" type="sphere" size=".01"/>
            <body name="head" pos="-.1 0 0">
                <geom name="output_end" type="sphere" size=".01"/>
            </body>
        </body>
    </worldbody></mujoco>
    """
    model = task.build(7, {"blueprint": bridge}).model
    trial = SimpleNamespace(exit_time=1, model=model, events=[])

    def hit(a, b, t):
        return {"event": "contact_end", "geoms": [a, b], "start": t, "impulse_ns": 0.02}

    first = hit("domino0", "input_end", 1.1)
    # Same-step impacts can arrive in either order in the contact journal.
    trial.events = [hit("output_end", "domino8", 1.1), first]
    assert arrival(trial) == 1.1
    trial.events = [hit("output_end", "domino8", 1.2), first]
    assert arrival(trial) == 1.2
    trial.events = [first, hit("output_end", "domino8", 1.05)]
    assert arrival(trial) is None
    trial.events = [hit("domino0", "bench", 1.1), hit("bench", "domino8", 1.2)]
    assert arrival(trial) is None
    trial.events = [hit("domino0", "input_end", 0.8), hit("output_end", "domino8", 1.2)]
    assert arrival(trial) is None


@pytest.mark.parametrize("name", ["pick-and-place", "light-chase"])
def test_restock_keeps_equipment_and_refreshes_the_order(name):
    task = load_task(name)
    world = task.build(14, {})
    for _ in range(100):
        world.step()
    if name == "light-chase":
        world.systems["panel"].streak = 4
    old_time = world.data.time
    fresh, layout = Maintenance(task, 14, {}).prepare(world, {"restock": True})
    assert layout == {} and fresh.revision == 1
    assert world.revision == 0 and fresh.data.time == old_time
    np.testing.assert_array_equal(fresh.data.qpos[:9], world.data.qpos[:9])
    if name == "light-chase":
        assert fresh.systems["panel"].streak == 0
        assert world.systems["panel"].streak == 4
    else:
        np.testing.assert_array_equal(
            fresh.data.joint("order_cube").qpos, task.build(15, {}).data.joint("order_cube").qpos
        )


def test_documented_task_contract(tmp_path):
    from pathlib import Path

    guide = (Path(__file__).parents[1] / "docs/tasks.md").read_text()
    directory = tmp_path / "pad"
    directory.mkdir()
    for language, name in [("markdown", "order.md"), ("python", "task.py")]:
        text = guide.split("```" + language + "\n", 1)[1].split("```", 1)[0]
        (directory / name).write_text(text)
    task = load_task(directory)
    assert task.title == "Landing on a pad"
    assert "10 mm" in task.order()
    world = task.build(12, {})
    assert world.model.geom("pad").size[2] == 0.003
    assert not task.score(record(tmp_path / "miss", task, world)).as_dict()["passed"]
    world = task.build(12, {})
    world.data.joint("order_cube").qpos[:3] = [0.48, 0.19, 0.0261]
    assert task.score(record(tmp_path / "hit", task, world)).as_dict()["passed"]
