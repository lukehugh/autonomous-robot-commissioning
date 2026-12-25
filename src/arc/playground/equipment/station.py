"""The editable equipment supplied to the on-site team. Distances are in metres."""

from pathlib import Path
from xml.etree import ElementTree as ET


def install_panda(root):
    robot = ET.parse(Path(__file__).with_name("panda.xml")).getroot()
    for section in ("worldbody", "actuator"):
        root.find(section).extend(robot.find(section))
    hand = root.find(".//body[@name='hand']")
    ET.SubElement(
        hand, "camera", name="wrist", pos="0.055 0 0.04", xyaxes="0 -1 0 -0.955 0 -0.297", fovy="74"
    )


def blueprint() -> ET.Element:
    """Return nominal equipment, before the order, table and arrivals are added."""
    root = ET.Element("mujoco")
    for section in ("worldbody", "asset", "actuator", "sensor"):
        ET.SubElement(root, section)
    ET.SubElement(root.find("worldbody"), "camera", name="overhead", pos="0.42 0 1.12", fovy="47")
    install_panda(root)
    return root
