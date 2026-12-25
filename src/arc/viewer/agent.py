"""Project recorded participant events without serving a raw role log."""

import json
from bisect import bisect_right
from decimal import Decimal

from arc.runtime.events import clean, previous_pi


def recorded_usd(record, name):
    """Read the previous factory and Flash tariffs at their fixed 0.15 scale."""
    if name + "_usd" in record:
        return record[name + "_usd"]
    return float(Decimal(str(record[name + "_cny"])) * Decimal("0.15"))


class Conversation:
    def __init__(self, root, *, include_thinking=False):
        self.root = root
        self.include_thinking = include_thinking
        self.rows = []
        self.offsets = {}
        self.anchors = []
        self.files = set()
        self.config = None

    def clock(self, event):
        if event["event"] in {
            "segment",
            "timing",
            "maintenance_begin",
            "maintenance_end",
            "shutdown",
        }:
            self.anchors.append(
                (event["wall_ns"], event["t"], event["event"] in {"maintenance_begin", "shutdown"})
            )

    def time_at(self, ns):
        """Start a new wall-to-simulation mapping at each clock sample and rebuild."""
        i = bisect_right(self.anchors, ns, key=lambda a: a[0]) - 1
        if i < 0:
            return 0.0
        start, t, paused = self.anchors[i]
        return round(t if paused else t + (ns - start) / 1e9, 3)

    def append(self, row, folder, role):
        if row["kind"] == "thinking" and not self.include_thinking:
            return
        t = self.time_at(row.pop("ns"))
        if "start_ns" in row:
            row["start"] = self.time_at(row.pop("start_ns"))
        if "until_ns" in row:
            row["until"] = self.time_at(row.pop("until_ns"))
        self.rows.append({**row, "t": t, "role": role, "session": folder.name})

    def participant(self, folder, role):
        log = folder / "events.jsonl"
        if log.is_file():
            with log.open("rb") as stream:
                stream.seek(self.offsets.get(log, 0))
                while (line := stream.readline()).endswith(b"\n"):
                    row = json.loads(line)
                    self.append(row, folder, role)
                    if row["kind"] == "thinking":
                        self.files.add(log)
                    self.offsets[log] = stream.tell()
        if (
            log not in self.files
            and self.config.get(role) == "pi"
            and (not log.is_file() or self.include_thinking)
            and (folder / "status.json").is_file()
        ):
            # Early runs have either no event file or one without thinking blocks.
            # Fill only the missing part of the recording and never modify the run.
            missing_all = not log.is_file()
            for row in previous_pi(folder / "agent.log.gz", include_thinking=self.include_thinking):
                if missing_all or row["kind"] == "thinking":
                    self.append(row, folder, role)
            self.files.add(log)

    def message(self, path, kind, role, ns):
        if path in self.files or not path.is_file():
            return
        item = {"kind": kind, "role": role, "t": self.time_at(ns)}
        try:
            text = path.read_text()
            if kind == "reply":
                reply = json.loads(text)
                text = reply["message"]
                if reply.get("decision") in ("approved", "partial", "declined", "clarify"):
                    item["decision"] = reply["decision"]
                for key in ("incurred", "quote"):
                    if bill := reply.get("bill", {}).get(key):
                        item[key] = {
                            "cost_usd": recorded_usd(bill, "cost"),
                            "lead_min": bill["lead_min"],
                            "down_min": bill["down_min"],
                        }
        except (OSError, ValueError, KeyError, TypeError):
            return
        self.rows.append({**item, "text": clean(text)})
        self.files.add(path)

    def poll(self, cursor):
        if self.config is None:
            path = self.root / "commissioning.json"
            if not path.is_file():
                return []
            self.config = json.loads(path.read_text())
        if not self.anchors:
            return []
        self.participant(self.root / "engineering", "engineer")
        for folder in sorted((self.root / "assistance").glob("[0-9]*")):
            request = folder / "brief/request.txt"
            if not request.is_file():
                continue
            reply = folder / "reply.json"
            if request in self.files and reply in self.files:
                self.participant(folder, "proxy")
                continue
            interval = folder / "interval.json"
            times = json.loads(interval.read_text()) if interval.is_file() else {}
            self.message(
                request,
                "request",
                "engineer",
                times.get("requested_ns") or request.stat().st_mtime_ns,
            )
            self.participant(folder, "proxy")
            if reply.is_file():
                self.message(
                    reply, "reply", "proxy", times.get("returned_ns") or reply.stat().st_mtime_ns
                )
        handoff = self.root / "handoff.json"
        if handoff.is_file() and handoff not in self.files:
            self.message(
                self.root / "delivery/report.md",
                "report",
                "engineer",
                json.loads(handoff.read_text())["time_ns"],
            )
            self.files.add(handoff)
        return self.rows[cursor:]
