"""Soft real-time loop. Only this thread touches the live physics state."""

import json
import logging
import time
from pathlib import Path

import numpy as np

from .record import CADENCE, Journal, snapshot
from .render import CameraWorker
from .rpc import Endpoint


def summary(samples):
    if not samples:
        return None
    return dict(
        zip(
            ("p50", "p95", "p99", "max"),
            (np.percentile(samples, [50, 95, 99, 100]) * 1e3).tolist(),
            strict=True,
        )
    )


def write_json(path, record):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, allow_nan=False))
    tmp.replace(path)


class Server:
    def __init__(self, world, *, address, log: Path, cameras=True, maintenance=None, task=None):
        self.world = world
        self.endpoint = Endpoint(address)
        self.journal = Journal(log)
        self.cameras = cameras
        self.worker = None
        self.maintenance = maintenance
        self.task = task
        self.finish_at = None
        self.stop = False
        self.sequence = 0

    def _prepare(self, world):
        worker = CameraWorker(world) if self.cameras else None
        if worker:
            worker.start()
        try:
            self.journal.segment(world)
        except Exception:
            if worker:
                worker.close()
            raise
        old, self.worker = self.worker, worker
        self.world = world
        if old:
            old.close()
        self.sequence = 0
        self.next_sample = world.data.time
        self.capture()

    def capture(self):
        w = self.world
        if w.data.time + 1e-8 >= self.next_sample:
            state = snapshot(w.model, w.data)
            self.journal.sample(state)
            if self.worker:
                self.worker.push(self.sequence, state)
            self.sequence += 1
            self.next_sample += 1 / CADENCE

    def maintain(self):
        """Read a single operator-side change. This directory is never mounted in the clients."""
        path = self.journal.root / "change.json"
        start = time.monotonic()
        self.journal.event("maintenance_begin", self.world.data.time)
        try:
            request = json.loads(path.read_bytes())
            candidate, layout = self.maintenance.prepare(self.world, request)
            self._prepare(candidate)
            self.maintenance.layout = layout
            if request == {"restock": True}:
                self.maintenance.seed += 1
            result = {"accepted": True, "layout": layout}
        except (ValueError, TypeError, KeyError) as err:
            result = {"accepted": False, "reason": str(err)[:240]}
        except Exception:
            logging.exception("Maintenance failed")
            result = {"accepted": False, "reason": "Could not prepare scene"}
        result.update(revision=self.world.revision, seconds=time.monotonic() - start)
        self.journal.event("maintenance_end", self.world.data.time, **result)
        path.unlink()
        self.journal.flush()
        write_json(self.journal.root / "receipt.json", result)

    def run(self):
        try:
            self._prepare(self.world)
            self.endpoint.start()
            self._loop()
        finally:
            if self.endpoint.thread.ident is not None:
                self.endpoint.close()
            if self.worker:
                self.worker.close()
            self.journal.close(self.world.data.time)

    def _loop(self):
        dt = self.world.model.opt.timestep
        record = {"address": self.endpoint.address, "dt": dt, "started_ns": time.time_ns()}
        write_json(self.journal.root / "ready.json", record)
        print(json.dumps(record), flush=True)
        start = window = time.monotonic()
        base = self.world.data.time
        lag = []
        steps = 0
        while not self.stop:
            if self.endpoint.stopping.is_set():
                raise RuntimeError("Public endpoint failed")
            due = start + (self.world.data.time - base)
            delay = due - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            lag.append(max(0.0, time.monotonic() - due))
            w = self.world
            if self.worker:
                self.worker.publish(w)
            self.endpoint.dispatch_one(w, self.journal)
            if (
                self.task
                and self.finish_at is None
                and steps % 5 == 0
                and (self.journal.root / "finish").exists()
            ):
                self.journal.event("finish", w.data.time)
                self.task.finish(w)
                self.finish_at = w.data.time + self.task.observe
            prev = w.data.time
            w.step()
            for kind, timestamp, fields in w.events:
                self.journal.event(kind, timestamp, **fields)
            w.events.clear()
            if abs(w.data.time - prev - dt) > 1e-7 or w.data.warning.number.any():
                self.journal.event("physics_fault", prev, warnings=w.data.warning.number.tolist())
                raise RuntimeError("Physics clock discontinuity or simulator warning")
            self.journal.touch(w.model, w.data)
            self.capture()
            if self.finish_at is not None and w.data.time >= self.finish_at:
                self.stop = True
            steps += 1
            if steps % 50 == 0:
                self.journal.flush()
            if (
                steps % 25 == 0
                and self.maintenance
                and (self.journal.root / "change.json").exists()
            ):
                before = time.monotonic()
                self.maintain()
                pause = time.monotonic() - before
                start += pause
                window += pause
            now = time.monotonic()
            if now - window >= 1:
                frames, skipped = self.worker.timings() if self.worker else ([], 0)
                self.journal.event(
                    "timing",
                    self.world.data.time,
                    wall_s=now - window,
                    steps=len(lag),
                    lag_ms=summary(lag),
                    frames=len(frames),
                    skipped=skipped,
                    render_ms=summary(frames),
                )
                self.journal.flush()
                lag.clear()
                window = now
