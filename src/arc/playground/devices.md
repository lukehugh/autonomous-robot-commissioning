# ARC Playground equipment manual

The cell has one seven-axis virtual Panda arm, an independently driven parallel gripper, and two pinhole RGB-D cameras. Motion is continuous during development, even when no client is connected. A command may collide, drop an object or fail partway. There is no automatic scene reset.

## As-built drawing

All positions below are in metres relative to the arm base. The right-handed axes are +x away from the robot base across the bench, +y to the left looking along +x, +z up. Bench top z = 0, x from -0.16 to 0.80, y from -0.40 to 0.40.

The tool centre point (TCP) is midway between the two finger contact pads. Its local +z points out of the palm toward the work. Local y is the jaw travel axis. At the supplied standby joint angles [0, -0.9, 0, -2.45, 0, 1.55, 0.7853981634] rad, tool x is parallel to base x and tool z points down. The pads are 0.020 wide along local x and 0.022 long along local z. Each reaches 0.011 past the TCP. The two drives each exert up to 25 N, with compliant contact. The commanded aperture is the gap between pads. The initial aperture is 0.080 m.

The overhead camera mount has an existing survey in the base frame. Its optical centre is (0.420, 0.000, 1.120), optical axis -z, image right +x and image down -y. This drawing is valid until the mount is moved. The wrist camera moves with the tool. Its nominal centre is (0.055, 0, -0.0634) in tool coordinates, image right is tool -y and optical axis approximately (-0.297, 0, 0.955). Both devices have aligned RGB and depth with no lens distortion. Intrinsics use pixel centres and the top left pixel is (0, 0).

## Python device SDK

The endpoint is in the ARC_STATION environment variable. Device calls use SI units. One connection serialises its calls. Different clients can run concurrently. Close the connection or use a context manager.

```python
from arc_robot_sdk import Workstation, Pose, DeviceError

cell = Workstation.connect(timeout=5)
print(cell.list_devices())
```

- Get a device with cell.arm("arm_01"), cell.gripper("gripper_01"), cell.camera("overhead") or cell.camera("wrist"). Each exposes get_info() returning a dictionary. cell.device(name) also works.
- Arm readback includes get_joint_positions() and get_joint_velocities() in radians and radians/s, and get_tcp_pose() returning Pose with position [x,y,z] and quaternion [w,x,y,z]. Quaternions rotate tool vectors to base axes. Joint limits are in get_info()["joint_limits"].
- Arm commands include move_joint(target, speed=1.0), move_linear(Pose(position, quaternion), speed=0.15) and servo_joint(target, duration=0.1). Joint targets are absolute lists of seven angles. Joint speeds range from 0.001 to 2 rad/s. Linear commands request a straight TCP path with interpolation of orientation. Translation speed ranges from 0.001 to 0.5 m/s. The controller computes joint setpoints online and bounds their speed. Acceleration and settling affect cycle times. Singularities, joint limits and contact can cause tracking errors. No collision avoidance or path feasibility check is supplied. Servo duration is 0.01 to 1 s, with the same joint speed limit.
- Gripper methods include move(width, speed=0.1), open(), close() and get_width(). Width ranges from 0 to 0.080 m, speed from 0.001 to 0.20 m/s. A motion ending indicates the end of drive travel time. Contact can prevent reaching the requested width. Drive force persists.
- A motion command returns a Motion handle immediately upon acceptance. Use handle.status() or handle.wait(timeout=30). Both return a dictionary with state. A wait raises DeviceError on a failed or cancelled motion and TimeoutError at the deadline. A timeout or a disconnect leaves accepted motion running. Both actuators support stop(), get_status() and is_moving(). A busy actuator rejects a new command except that servo commands may supersede servo commands. Motion history retains 128 recent entries. Maintenance interrupts active commands. Errors include a machine-readable DeviceError.code.
- Camera get_info() includes fx, fy, cx, cy, width, height and fps. The latest camera.read() frame supplies rgb (480, 640, 3) uint8 in RGB order, depth (480, 640) float32 optical-axis metres, sequence, timestamp in seconds and revision. Arrays are read-only. The cameras capture together at a nominal 30 Hz, but network reads can return duplicate or different exposures. Exposure numbers restart on maintenance.
