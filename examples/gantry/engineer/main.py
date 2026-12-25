"""A scripted protocol example. No LLM, hosted API, or simulator access."""

import base64
import io
import json
import subprocess
import time
from pathlib import Path

from arc_robot_sdk import Workstation
from PIL import Image


def desk(*args):
    return json.loads(subprocess.check_output(["commission", *args], text=True))


def emit(kind, **fields):
    print(json.dumps({"arc": kind, **fields}), flush=True)


def inspect_devices(cell, step):
    emit("tool", name="list_devices", id=step, text=step)
    devices = cell.list_devices()
    emit("result", id=step, text=", ".join(devices))
    return devices


def exposure(camera):
    buf = io.BytesIO()
    Image.fromarray(camera.read().rgb).save(buf, format="PNG")
    return {
        "type": "image",
        "mimeType": "image/png",
        "data": base64.b64encode(buf.getvalue()).decode(),
    }


def test_cycle(camera):
    emit("tool", name="read", id="before", text="overhead.read()")
    emit("result", id="before", images=[exposure(camera)])
    emit("tool", name="test_cycle", id="cycle", text="python /agent/program/main.py")
    subprocess.run(["python", "/agent/program/main.py"], check=True)
    emit("result", id="cycle", text="Test cycle finished.", images=[exposure(camera)])


def main():
    project = Path(__file__).parent
    assert json.loads(Path("/brief/job.json").read_text())["task"] == "pick-and-place"
    with Workstation.connect() as cell:
        assert "arm_01" in inspect_devices(cell, "Before installation")
        ticket = desk(
            "help-request",
            "--background",
            "--message",
            "Install our stocked XYZ gantry, retaining the gripper and overhead camera. "
            "Please return the nominal origin in a file.",
            "--attach",
            "/brief/order.md",
        )
        # Work can continue while the on-site team is busy.
        print(desk("status"), flush=True)
        while True:
            answer = desk("poll", str(ticket["request_id"]))
            if not answer["pending"]:
                break
            time.sleep(0.3)
        print(answer["decision"], flush=True)
        origin = json.loads((Path(answer["directory"]) / "origin.json").read_text())
        assert origin == [0.44, 0, 0.19]
        devices = inspect_devices(cell, "After installation")
        assert "arm_01" not in devices and "set_z" in devices
        test_cycle(cell.camera("overhead"))
    report = Path("report.md")
    report.write_text(
        "One test cycle completed on the XYZ gantry. The controller uses the overhead "
        "camera and the supplied origin. Fresh jobs still need independent inspection."
    )
    desk("submit", "--program", str(project / "program"), "--report", str(report))


if __name__ == "__main__":
    main()
