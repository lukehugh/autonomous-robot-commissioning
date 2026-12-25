import socket
import time
from concurrent.futures import ThreadPoolExecutor

import msgpack
import pytest
from arc_robot_sdk import DeviceError, Workstation

from arc.sim import Rejected
from arc.sim.rpc import decode
from arc.sim.server import Server


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"junk",
        msgpack.packb([]),
        msgpack.packb({"v": 2}),
        msgpack.packb(dict(v=1, id="abc", method="test", device="x", params={"a": float("nan")})),
        msgpack.packb(dict(v=1, id="abc", method="test", device="x", params={"a": b"bytes"})),
    ],
)
def test_malformed_input(raw):
    with pytest.raises(Rejected):
        decode(raw)


def test_public_api_restricted(world):
    for name, device in world.devices.items():
        for method in (
            "__class__",
            "step",
            "model",
            "data",
            "inherit",
            "update",
            "dispatch",
            "hold",
            "reset",
        ):
            with pytest.raises(Rejected):
                world.call(name, method, {})
        assert world.call(name, "get_info", {})["type"] == device.kind
        with pytest.raises(Rejected):
            world.call(name, "get_info", {"extra": True})


def test_async_clients_and_stop(world, tmp_path):
    # Some sandboxes deny AF_INET before libzmq can report a Python exception.
    try:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
    except PermissionError:
        pytest.skip("This environment prohibits TCP loopback")
    server = Server(world, address="tcp://127.0.0.1:*", log=tmp_path / "test", cameras=False)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(server.run)
        try:
            address = server.endpoint.bound.result(timeout=3)
            with Workstation.connect(address) as first, Workstation.connect(address) as second:
                assert set(first.list_devices()) == set(world.devices)
                a = first.arm("arm_01")
                b = second.arm("arm_01")
                move = a.move_joint([0.35, *a.get_joint_positions()[1:]], 0.4)
                with pytest.raises(DeviceError, match="busy"):
                    b.move_joint(b.get_joint_positions())
                with pytest.raises(TimeoutError):
                    move.wait(0.01)
                assert b.is_moving()
                b.stop()
                with pytest.raises(DeviceError, match="stopped"):
                    move.wait()
                start = world.data.time
                time.sleep(0.1)
                assert world.data.time > start + 0.02
                with pytest.raises(DeviceError, match="unknown_method"):
                    b.call("reset")
                with pytest.raises(TypeError):
                    second.camera("arm_01")
                with pytest.raises(DeviceError, match="invalid"):
                    a.move_joint([0])
                with pytest.raises(DeviceError, match="warming_up"):
                    second.camera("overhead").read(timeout=0.05)
        finally:
            server.stop = True
            task.result(timeout=5)
    assert not server.endpoint.thread.is_alive()


@pytest.mark.parametrize("device", ["arm_01", "gripper_01"])
def test_network_reply_matches_logged_state_if_motion_finishes_before_pack(world, device):
    """A late network thread must see the value at dispatch, even across a physics step."""
    from arc.sim.rpc import Call, Endpoint

    captured = []

    class Journal:
        def event(self, kind, t, **fields):
            captured.append(msgpack.packb(fields["result"]))

    actuator = world.devices[device]
    motion = actuator.begin(0.2)
    endpoint = Endpoint("inproc://snapshot")
    call = Call("test", device, "motion_status", {"motion_id": motion})
    endpoint.mailbox.put_nowait(call)
    endpoint.dispatch_one(world, Journal())
    # The physics thread can update the history before the socket worker serializes.
    actuator.finish("limit", "Target outside joint limits")
    assert msgpack.packb(call.result.result()) == captured[0]
    assert call.result.result()["state"] == "running"
    assert actuator.motion_status(motion)["state"] == "limit"
