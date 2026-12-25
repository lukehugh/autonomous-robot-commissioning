"""Small Docker CLI adapter. Each experiment owns a new, internal, isolated bridge."""

import json
import os
import struct
import subprocess
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from arc import __version__
from arc.benchmark import task_dirs


def docker(*args, check=True, timeout=30):
    return subprocess.run(
        ["docker", *args], check=check, text=True, capture_output=True, timeout=timeout
    )


@contextmanager
def pinned_images(stages):
    """Keep each image reachable across gaps between containers, even during a rebuild."""
    repository = "arc-session-" + uuid.uuid4().hex
    pins = []
    ids = {}
    try:
        for stage in dict.fromkeys(stages.values()):
            source = (
                stage.removeprefix("image:")
                if stage.startswith("image:")
                else f"arc-{stage}:{__version__}"
            )
            tag = f"{repository}:{len(pins)}"
            result = docker("image", "tag", "--", source, tag, check=False)
            if result.returncode:
                raise ValueError(f"Cannot pin local image {source}. {result.stderr.strip()}")
            pins.append(tag)
            ids[stage] = docker("image", "inspect", "--format", "{{.Id}}", tag).stdout.strip()
        yield {name: ids[stage] for name, stage in stages.items()}
    finally:
        if pins:
            docker("image", "rm", "--no-prune", "--", *pins, check=False)


def mount(folder: Path, where: str, *, readonly=True):
    source = folder.resolve(strict=True)
    if "," in str(source):
        raise ValueError("Docker mount paths cannot contain commas")
    return ["--mount", f"type=bind,src={source},dst={where}" + (",readonly" if readonly else "")]


def flags(name, network, *, cpus=2, memory=2048):
    return [
        "docker",
        "run",
        "--pull=never",
        "--rm",
        "--init",
        "--name",
        name,
        "--network",
        network,
        "--log-driver=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=160",
        f"--cpus={cpus}",
        f"--memory={memory}m",
        f"--memory-swap={memory}m",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,size=512m,mode=1777",
        "--tmpfs",
        "/work:rw,nosuid,nodev,size=768m,mode=1777",
        *(["--dns=127.0.0.1"] if network != "none" else []),
    ]


def stop(name, process):
    if process.poll() is None:
        docker("stop", "-t", "4", name, check=False)
    try:
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        docker("rm", "-f", name, check=False)
        process.kill()
        process.wait(timeout=3)


def share(folder):
    """Only copied, public input files become readable by the non-root role uid."""
    folder.chmod(0o755)
    for file in folder.rglob("*"):
        if file.is_symlink():
            raise ValueError("No symlinks in a role input")
        file.chmod(0o755 if file.is_dir() else 0o644)


def run_offline(cell, program: Path, *, timeout: float, onsite: Path | None = None):
    """Cold start from frozen inputs on tmpfs. Untrusted code runs only in the container."""
    name = cell.name + ("-onsite" if onsite else "-production")
    share(program)
    command = [
        *flags(name, cell.network),
        *mount(program, "/input"),
        *mount(cell.job, "/job"),
        "-e",
        "ARC_STATION=station:8000",
        "-e",
        "ARC_JOB=/job",
        "--user",
        "10001:10001",
        cell.images["offline"],
        "python",
        "-c",
        "import shutil,os,sys; shutil.copytree('/input','/work/job'); os.chdir('/work/job'); "
        "os.execv(sys.executable,[sys.executable,'main.py'])",
    ]
    start = time.monotonic()
    with ((onsite or cell.root) / "production.log").open("xb") as log:
        proc = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
        )
        # Keep at most 4 MiB. Drain output without parsing agent-controlled data.
        output = drain(proc.stdout, log, 4 * 1024**2)
        try:
            code = proc.wait(timeout=timeout)
            result = {"exit": code, "timeout": False}
        except subprocess.TimeoutExpired:
            result = {"exit": None, "timeout": True}
        finally:
            stop(name, proc)
            output.join(timeout=4)
    result["elapsed_s"] = time.monotonic() - start
    return result


def drain(stream, sink, limit):

    def worker():
        left = limit
        with stream:
            while block := stream.read1(65536):
                if left > 0:
                    sink.write(block[:left])
                    left -= len(block)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    return thread


class Cell:
    def __init__(
        self,
        task,
        root: Path,
        seed: int,
        images: dict,
        layout=None,
        *,
        development=False,
        gpu=False,
    ):
        self.name = "arc-" + uuid.uuid4().hex[:14]
        self.task = task
        self.development = development
        self.gpu = gpu
        self.job = root.parent / "job"
        self.network = self.name + "-net"
        self.root = root
        self.seed = seed
        self.images = images
        self.layout = layout or {}
        self.world = root / "world"
        self.lock = threading.Lock()

    @contextmanager
    def running(self):
        self.root.mkdir(parents=True, exist_ok=False, mode=0o700)
        share(self.job)
        builtin = self.task.root in task_dirs()
        inputs = {
            "task": self.task.slug if builtin else "/task",
            "seed": self.seed,
            "options": self.task.options,
            "layout": self.layout,
            "development": self.development,
        }
        (self.root / "input.json").write_text(json.dumps(inputs, allow_nan=False))
        docker(
            "network",
            "create",
            "--internal",
            "--opt",
            "com.docker.network.bridge.gateway_mode_ipv4=isolated",
            self.network,
        )
        try:
            argv = [
                *flags(self.name, self.network),
                "--network-alias",
                "station",
                *(
                    ["--gpus", "device=0"]
                    if self.gpu
                    else ["-e", "LIBGL_ALWAYS_SOFTWARE=1", "-e", "EGL_PLATFORM=surfaceless"]
                ),
                "--user",
                f"{os.getuid()}:{os.getgid()}",
                *mount(self.root, "/results", readonly=False),
                *([] if builtin else mount(self.task.root, "/task")),
                self.images["world"],
            ]
            with (self.root / "workstation.log").open("xb") as log:
                proc = subprocess.Popen(
                    argv, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT
                )
                self.process = proc
                try:
                    self._ready()
                    yield self
                finally:
                    stop(self.name, proc)
                if proc.returncode != 0:
                    raise RuntimeError(
                        f"Unclean workstation exit. Inspect {self.root}/workstation.log"
                    )
        finally:
            docker("network", "rm", self.network, check=False)

    def _ready(self):
        deadline = time.monotonic() + 40
        while not (self.world / "ready.json").is_file():
            if self.process.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError(f"Station unavailable. Inspect {self.root}/workstation.log")
            time.sleep(0.05)

    def inspect(self):
        """The role containers cannot write this signal or extend the job deadline."""
        (self.world / "finish").touch()
        self.process.wait(timeout=self.task.observe + 20)

    def note(self, kind, label, detail=""):
        """Use the latest flushed simulation timestamp for the public activity track."""
        with self.lock:
            scene = max(self.world.glob("scene-*"))
            row = json.loads((scene / "manifest.json").read_text())["width"] * 8
            with (scene / "states.f64").open("rb") as f:
                rows = os.fstat(f.fileno()).st_size // row
                t = 0.0
                if rows:
                    f.seek((rows - 1) * row)
                    t = struct.unpack("<d", f.read(8))[0]
            entry = {
                "event": "activity",
                "kind": kind,
                "label": label,
                "detail": detail,
                "t": t,
                "wall_ns": time.time_ns(),
            }
            with (self.world / "activity.jsonl").open("a") as stream:
                stream.write(json.dumps(entry) + "\n")

    def change(self, request):
        receipt = self.world / "receipt.json"
        receipt.unlink(missing_ok=True)
        draft = self.world / "draft.json"
        draft.write_text(json.dumps(request, allow_nan=False))
        draft.replace(self.world / "change.json")
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and self.process.poll() is None:
            if receipt.exists():
                result = json.loads(receipt.read_text())
                if result["accepted"]:
                    self.layout = result["layout"]
                return result
            time.sleep(0.05)
        raise RuntimeError("No maintenance acknowledgement")


def operator_view(cell, output):
    """Use the same camera API as the engineer, without giving the proxy device access."""
    if not cell.task.camera:
        return
    name = cell.name + "-photo"
    command = [
        *flags(name, cell.network),
        cell.images["offline"],
        "python",
        "-c",
        "import sys; from PIL import Image; from arc_robot_sdk import Workstation; "
        "w=Workstation.connect('station:8000'); "
        "Image.fromarray(w.camera(sys.argv[1]).read().rgb).save(sys.stdout.buffer,'PNG'); w.close()",
        cell.task.camera,
    ]
    with output.open("xb") as file:
        proc = subprocess.Popen(command, stdout=file, stdin=subprocess.DEVNULL)
        try:
            if proc.wait(timeout=15) != 0:
                output.unlink(missing_ok=True)
        finally:
            stop(name, proc)
