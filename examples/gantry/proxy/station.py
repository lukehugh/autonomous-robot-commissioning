"""Example replacement. A stocked XYZ table with three slides and a reused gripper.

All quantities are SI. The slides are idealized, gravity compensated linear servos.
The dimensions, masses, payload and drive gains are illustrative bench parameters.
"""

from xml.etree import ElementTree as ET


def blueprint():
    root = ET.fromstring("""
    <mujoco>
      <asset />
      <worldbody>
        <camera name="overhead" pos="0.42 0 1.12" fovy="47" />
      </worldbody>
      <actuator />
      <sensor />
    </mujoco>""")
    world = root.find("worldbody")
    drives = root.find("actuator")
    sensors = root.find("sensor")

    def block(parent, xyz, half_size, color=".59 .67 .72 1", **attributes):
        return ET.SubElement(
            parent, "geom", type="box", pos=xyz, size=half_size, rgba=color, **attributes
        )

    def axis(parent, name, vector, limits, force, kv):
        body = ET.SubElement(parent, "body", name="slide_" + name, gravcomp="1")
        ET.SubElement(
            body,
            "joint",
            name=name,
            type="slide",
            axis=vector,
            range=limits,
            armature=".035",
            damping="2",
        )
        ET.SubElement(
            drives,
            "position",
            name="set_" + name,
            joint=name,
            kp="3000",
            kv=kv,
            ctrlrange=limits,
            forcerange=f"-{force} {force}",
        )
        ET.SubElement(sensors, "jointpos", name="read_" + name, joint=name)
        return body

    frame = ET.SubElement(world, "body", name="frame", pos=".44 0 0")
    for x in ("-.195", ".195"):
        for y in ("-.294", ".294"):
            block(frame, f"{x} {y} .14", ".014 .014 .14")
            block(frame, f"{x} {y} .01", ".024 .024 .01", ".1 .16 .21 1")
        block(frame, f"{x} 0 .294", ".014 .316 .014")
        block(frame, f"{x} 0 .309", ".007 .315 .001", ".11 .19 .25 1")

    bridge = axis(frame, "y", "0 1 0", "-.26 .26", 60, "100")
    for y in ("-.023", ".023"):
        block(bridge, f"0 {y} .322", ".21 .008 .011", mass=".18")
    carriage = axis(bridge, "x", "1 0 0", "-.13 .13", 45, "74")
    block(carriage, "0 0 .322", ".028 .042 .018", ".96 .32 .08 1", mass=".18")
    head = axis(carriage, "z", "0 0 1", "-.18 0", 40, "56")
    block(head, "0 0 .36", ".010 .010 .12", mass=".09")
    block(head, "0 0 .233", ".023 .062 .014", ".11 .16 .21 1", mass=".12")
    ET.SubElement(head, "site", name="tcp", pos="0 0 .19", size=".001", rgba="0 0 0 0")
    for i, sign in enumerate((1, -1), 1):
        finger = ET.SubElement(
            head, "body", name=f"jaw_body{i}", pos=f"0 {sign * 0.04} .19", gravcomp="1"
        )
        joint = f"finger_joint{i}"
        ET.SubElement(
            finger,
            "joint",
            type="slide",
            name=joint,
            axis=f"0 {sign} 0",
            range="0 .04",
            ref=".04",
            damping="3",
        )
        block(finger, f"0 {sign * 0.006} .021", ".010 .005 .010", mass=".007")
        block(
            finger,
            f"0 {sign * 0.005} 0",
            ".010 .005 .011",
            ".13 .16 .2 1",
            name=f"pad{i}",
            mass=".008",
            friction="1.6 .01 .0005",
            condim="4",
            solref=".005 1",
            solimp=".95 .99 .001",
        )
        ET.SubElement(
            drives,
            "position",
            name=f"jaw{i}",
            joint=joint,
            kp="2200",
            kv="26",
            ctrlrange="0 .04",
            forcerange="-25 25",
        )
    return root
