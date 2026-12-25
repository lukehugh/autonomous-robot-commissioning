"""A short-lived participant with a private bridge and one role-specific interface."""

import gzip
import json
import subprocess
import threading
import time
import uuid
from pathlib import Path

from .bridge import bridge
from .budget import Exhausted
from .containers import drain, flags, mount, share, stop
from .events import AgentLog


class Role:
    def __init__(self, name, root: Path, provider, deadline, image, handle, actor, *, parent=None):
        self.name = name
        self.root = root
        self.provider = provider
        self.deadline = deadline
        self.image = image
        self.actor = actor
        self.parent = parent
        self.handle = handle
        self.model_lock = threading.Lock()
        self.desk_lock = threading.Lock()
        self.closed = False
        self.completed = threading.Event()
        self.fault = None
        self.services = None
        self.brief = root / "brief"
        self.brief.mkdir(parents=True)

    def available(self):
        return (
            not self.closed
            and not self.completed.is_set()
            and time.monotonic() < self.deadline
            and (self.parent is None or self.parent.available())
        )

    def stop_reason(self):
        if self.completed.is_set():
            return "completed"
        if self.fault:
            return "platform_error"
        if time.monotonic() >= self.deadline:
            return "time_limit"
        if self.parent and not self.parent.available():
            return "shift_ended"
        return "ended"

    def route(self, path, data):
        if not self.available():
            raise Exhausted()
        if path == "/status":
            return {
                "role": self.name,
                "seconds_left": int(self.deadline - time.monotonic()),
                **(self.provider.status() if self.provider else {}),
                **({"services": self.services.totals()} if self.services else {}),
            }
        if not self.desk_lock.acquire(blocking=False):
            raise ValueError("Desk busy")
        try:
            if not self.available():
                raise Exhausted()
            return self.handle(self, path, data)
        finally:
            self.desk_lock.release()

    def run(self, prompt, *, network="none"):
        (self.brief / "assignment.md").write_text(prompt)
        share(self.brief)
        name = "arc-" + self.name + "-" + uuid.uuid4().hex[:14]
        started = time.time_ns()
        with (
            bridge(self) as socketdir,
            gzip.open(self.root / "agent.log.gz", "wb") as output,
            (self.root / "events.jsonl").open("xb", buffering=0) as events,
        ):
            source = self.actor if isinstance(self.actor, Path) else None
            actor = (
                "python"
                if source
                else ("custom" if self.actor.startswith("image:") else self.actor)
            )
            cmd = [
                *flags(name, network),
                *mount(self.brief, "/brief"),
                *mount(socketdir, "/bridge"),
                *(mount(source, "/agent") if source else []),
                "--user",
                "10001:10001",
                "-e",
                f"ARC_ACTOR={actor}",
                "-e",
                f"ARC_ROLE={self.name}",
                "-e",
                "ARC_JOB=/brief",
                "-e",
                "ARC_BRIDGE=/bridge/rpc.sock",
            ]
            if self.provider:
                cmd += [
                    "-e",
                    f"ARC_MODEL={self.provider.models[self.name]}",
                    "-e",
                    f"ARC_MODEL_PROFILE={self.provider.profile}",
                ]
                if actor != "custom":
                    cmd += ["-e", "ARC_BASE_URL=http://127.0.0.1:8219/v1"]
            if network != "none":
                cmd += ["-e", "ARC_STATION=station:8000"]
            proc = subprocess.Popen(
                [*cmd, self.image],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            log = drain(proc.stdout, AgentLog(output, events, actor == "pi"), 128 * 1024**2)
            if actor == "human":
                print(
                    f"Join the {self.name} container with  docker exec -it {name} bash\n"
                    "Read /brief/assignment.md inside the container.",
                    flush=True,
                )
            try:
                while proc.poll() is None and self.available() and not self.fault:
                    self.completed.wait(0.15)
                reason = self.stop_reason()
            finally:
                self.closed = True
                if self.completed.is_set():
                    try:
                        proc.wait(timeout=0.6)
                    except subprocess.TimeoutExpired:
                        pass
                stop(name, proc)
                log.join(timeout=5)
        with self.model_lock:
            pass
        with self.desk_lock:
            pass
        status = {
            "role": self.name,
            "started_ns": started,
            "ended_ns": time.time_ns(),
            "exit": proc.returncode,
            "reason": reason,
            "fault": self.fault,
        }
        (self.root / "status.json").write_text(json.dumps(status, indent=2))
        return status
