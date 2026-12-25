"""A scripted demonstration of the source installation and files protocol."""

import json
import shutil
import subprocess
from pathlib import Path


def main():
    assert "XYZ gantry" in Path("/brief/request.txt").read_text()
    assert Path("/brief/attachments/order.md").is_file()
    assert not Path("/opt/src/arc").exists()
    print(
        json.dumps(
            {
                "arc": "message",
                "text": "The XYZ kit is in stock. I can reuse the existing gripper and overhead camera.",
            }
        ),
        flush=True,
    )
    shutil.copyfile(Path(__file__).with_name("station.py"), "station/station.py")
    Path("drawings").mkdir()
    Path("drawings/origin.json").write_text(json.dumps([0.44, 0, 0.19]))
    bill = {
        "incurred": {
            "lead_min": 60,
            "steps": [
                {
                    "work": "Allocate stocked XYZ bench kit",
                    "basis": "Illustrative internal kit cost",
                    "buy_usd": 162,
                    "evidence": "rough",
                },
                {
                    "work": "Swap the assembly and reuse the jaw tooling",
                    "basis": "Two bolt-on operations at the factory anchor",
                    "tech_min": 40,
                    "down_min": 40,
                    "evidence": "analogy",
                },
                {
                    "work": "Check travel, camera clearance and the origin",
                    "basis": "Two drawing and calibration checks",
                    "eng_min": 20,
                    "down_min": 20,
                    "evidence": "analogy",
                },
            ],
        }
    }
    Path("bill.json").write_text(json.dumps(bill))
    subprocess.run(
        [
            "commission",
            "reply",
            "--decision",
            "approved",
            "--message",
            "XYZ table installed. Drives set_x, set_y, set_z accept offsets in metres "
            "from the supplied nominal origin. Encoders read_x, read_y, read_z use "
            "the same convention. The overhead camera and jaw API are unchanged.",
            "--station",
            "station",
            "--files",
            "drawings",
            "--bill",
            "bill.json",
        ],
        check=True,
    )


if __name__ == "__main__":
    main()
