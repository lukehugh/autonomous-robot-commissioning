# ARC Robot SDK

Use `arc-robot-sdk` to control a running [ARC workstation](https://github.com/lukehugh/autonomous-robot-commissioning) from Python 3.12 or 3.13. The client needs NumPy, MessagePack and PyZMQ. It can run separately from the simulator.

From the repository root, use `uv sync --locked` for the full workspace. To install only the client in an active virtual environment, run `uv pip install ./packages/arc-robot-sdk`. Import it as `arc_robot_sdk`.

Start `uv run arc serve pick-and-place` and connect from a separate process.

```python
from arc_robot_sdk import Workstation

with Workstation.connect() as cell:
    print(cell.list_devices())
    arm = cell.arm("arm_01")
    print(arm.get_tcp_pose())
    camera = cell.camera("overhead")
    print(camera.get_info())
    frame = camera.read()
    print(frame.timestamp, frame.rgb.shape, frame.depth.shape)

    joint = arm.get_joint_positions()
    joint[0] += 0.05
    motion = arm.move_joint(joint, speed=0.3)
    print(motion.status())
    motion.wait(timeout=5)
```

The endpoint comes from an explicit host and port, `ARC_STATION` or the local default `127.0.0.1:8000`, in that order. The production runner supplies the environment variable. Create a connection per independent client. Each client serializes requests.

Device calls use SI units and scalar-first quaternions. A motion returns a handle as soon as the station accepts it. A timeout leaves the motion running. A lost reply may follow a successful command. Check state before attempting the operation again.

The typed arm, gripper and camera APIs are described in the [equipment manual](https://github.com/lukehugh/autonomous-robot-commissioning/blob/main/src/arc/playground/devices.md). `cell.device(name).call(method, **params)` reaches extra named instruments and third-party devices. See the [wire and role protocols](https://github.com/lukehugh/autonomous-robot-commissioning/blob/main/docs/protocol.md) for clients in other languages.
