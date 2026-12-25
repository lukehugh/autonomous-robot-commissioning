"""Source revisions for a trial. Never import, unpack, or execute operator files here."""

import hashlib
import json
import shutil
import subprocess
import time
import uuid
from pathlib import Path

from .artifacts import decode_files, manifest, save_files
from .containers import drain, flags, mount, share, stop


def compile_design(source: Path, image: str, timeout: float):
    """Only the submitted copy is mounted, read-only. Capture bounded output as data."""
    name = "arc-build-" + uuid.uuid4().hex[:12]
    share(source)
    cmd = [
        *flags(name, "none", cpus=1, memory=1024),
        *mount(source, "/project"),
        "--entrypoint",
        "python",
        "-e",
        "MUJOCO_GL=glfw",
        image,
        "/opt/client/build.py",
    ]
    xml = source.parent / "model.xml"
    log = source.parent / "build.log"
    with xml.open("xb") as output, log.open("xb") as errors:
        p = subprocess.Popen(
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
        streams = [drain(p.stdout, output, 256 * 1024 + 1), drain(p.stderr, errors, 16384)]
        try:
            code = p.wait(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Station build timed out") from exc
        finally:
            stop(name, p)
            for thread in streams:
                thread.join(timeout=4)
    if code:
        detail = log.read_text(errors="replace").strip().splitlines()
        raise ValueError(
            "Station build failed. " + (detail[-1][:300] if detail else "Check blueprint()")
        )
    if not 0 < xml.stat().st_size <= 256 * 1024:
        raise ValueError("Expected at most 256 KiB of MJCF")
    return xml.read_text()


class Workshop:
    def __init__(self, initial):
        self.current = initial
        self.files = manifest(initial)
        self.revision = 0
        self.model_sha256 = None

    def prepare(self, brief):
        if manifest(self.current) != self.files:
            raise ValueError("Station source changed outside the trial")
        shutil.copytree(self.current, brief / "station")

    def submit(self, role, cell, encoded):
        """Authorize publication only after the live world acknowledges this exact build."""
        token = f"work-{time.time_ns()}"
        attempt = role.root / token
        source = attempt / "station"
        receipt = {"accepted": False, "seconds": 0.0}
        proposal = {"parent_revision": self.revision}
        try:
            files = decode_files(encoded)
            if "station.py" not in files:
                raise ValueError("Submit the complete station project")
            save_files(source, files)
            hashes = manifest(source)
            proposal["files"] = hashes
            if hashes == self.files:
                raise ValueError("No source edits submitted")
            # No operator-supplied file ever enters the live simulator's filesystem.
            for path, digest in self.files.items():
                if path.startswith("assets/") and hashes.get(path) != digest:
                    raise ValueError("Keep the installed meshes. Embed new meshes in the design.")
            remaining = role.deadline - time.monotonic()
            if remaining <= 0:
                raise ValueError("Operator deadline passed")
            xml = compile_design(source, cell.images["proxy"], min(20, remaining))
            if not role.available():
                raise ValueError("Operator deadline passed")
            if cell.layout.get("blueprint") == xml:
                raise ValueError("The generated design is unchanged")
            proposal["model_sha256"] = hashlib.sha256(xml.encode()).hexdigest()
            receipt = cell.change({"blueprint": xml})
        except ValueError as err:
            receipt["reason"] = str(err)[:400]
        if receipt["accepted"]:
            self.current, self.files = source, hashes
            self.revision = receipt["revision"]
            self.model_sha256 = proposal["model_sha256"]
        record = {
            "proposal": proposal,
            "receipt": {k: v for k, v in receipt.items() if k != "layout"},
        }
        (role.root / f"{token}.json").write_text(json.dumps(record, indent=2))
        return receipt

    def freeze(self, root, layout):
        """Keep the installed source outside the production program's mount."""
        xml = layout.get("blueprint")
        digest = hashlib.sha256(xml.encode()).hexdigest() if xml is not None else None
        if digest != self.model_sha256:
            raise ValueError("Live model differs from approved design")
        target = root / "installed"
        shutil.copytree(self.current, target)
        if manifest(target) != self.files:
            raise ValueError("Installed project differs from approved source")
        result = {"files": self.files, "revision": self.revision}
        if self.revision:
            result["model_sha256"] = self.model_sha256
        return result
