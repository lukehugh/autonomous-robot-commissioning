"""Check the public examples without loading any private run directories."""

import base64
import gzip
import hashlib
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
EXAMPLE = ROOT / "examples/spell-it"


def recordings(page):
    html = page.read_bytes()
    assert b"connect-src 'none'" in html
    match = re.search(rb'id="recording">\s*([a-zA-Z0-9+/=]+)\s*</script>', html)
    if not match:
        pytest.fail(f"Missing replay payload in {page.name}")
    return json.loads(gzip.decompress(base64.b64decode(match[1], validate=True)))


@pytest.mark.parametrize("page", sorted(DOCS.glob("*.html")), ids=lambda p: p.name)
def test_shared_examples_do_not_include_host_records(page):
    # Check decoded content without printing any matching private text into CI logs.
    for run in recordings(page):
        if re.search(
            r"(?i)/home/|/Users/|/root/\.config|\.sse\.gz|api_keys/|"
            r"Bearer\s+[A-Z0-9._-]{16,}|(?<!\w)sk-[a-z0-9_-]{20,}|"
            r"-----BEGIN [A-Z ]*PRIVATE\sKEY-----",
            json.dumps(run, ensure_ascii=False),
        ):
            pytest.fail(f"Review the embedded data in {page.name} locally before sharing")


def test_spell_it_inspections_match_the_recording_and_released_controller():
    evidence = json.loads((EXAMPLE / "inspections.json").read_text())
    (session,) = recordings(DOCS / "spell-it.html")
    assert session["task"] == evidence["task"]
    assert session["options"]["word"] == evidence["word"]
    engineering, *trials = session["clips"]
    command = next(
        row["text"]
        for row in engineering["agent"]
        if row["kind"] == "tool" and "cat > /work/program/main.py" in row["text"]
    )
    submitted = command.split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0].encode() + b"\n"
    current = (EXAMPLE / "delivery/main.py").read_bytes()
    assert current == submitted.replace(b"from arc_sdk import ", b"from arc_robot_sdk import ", 1)
    assert hashlib.sha256(submitted).hexdigest() == evidence["recorded"]["program_sha256"]
    assert hashlib.sha256(current).hexdigest() == evidence["release"]["program_sha256"]
    for job, recorded, release in zip(
        trials, evidence["recorded"]["trials"], evidence["release"]["trials"], strict=True
    ):
        score = job["score"]
        assert recorded["seed"] == release["seed"]
        assert score["passed"] and recorded["passed"] and release["passed"]
        assert score["elapsed_s"] == recorded["elapsed_s"]
        for key, value in score["metrics"].items():
            assert recorded[key] == value
