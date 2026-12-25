"""One help desk per commissioning session. Production has no desk."""

import base64
import json
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from arc.sim.server import write_json

from .artifacts import decode_files, freeze, manifest, save_files
from .containers import operator_view, run_offline
from .roles import Role
from .services import ServiceBook
from .workshop import Workshop

HERE = Path(__file__).parent


def message(payload):
    value = payload["message"]
    if not isinstance(value, str) or not value.strip() or len(value) > 16000 or "\x00" in value:
        raise ValueError("Provide a message of up to 16,000 characters")
    return value


class Desk:
    def __init__(self, cell, root: Path, provider, deadline, proxy, proxy_seconds, service_usd):
        self.cell, self.root, self.provider, self.deadline = cell, root, provider, deadline
        self.proxy, self.proxy_seconds = proxy, proxy_seconds
        self.history = []
        self.delivery = None
        self.workshop = None
        self.requests = {}
        self.worker = ThreadPoolExecutor(1, thread_name_prefix="assistance")
        if cell.task.equipment:
            initial = root / "equipment"
            shutil.copytree(
                cell.task.equipment, initial, ignore=shutil.ignore_patterns("__pycache__")
            )
            self.workshop = Workshop(initial)
        self.services = ServiceBook(json.loads((HERE / "factory.json").read_text()), service_usd)
        write_json(root / "services.json", self.services.snapshot())

    def close(self):
        self.worker.shutdown(wait=True)
        for reply in self.requests.values():
            reply.result()

    def prepare(self, role):
        shutil.copytree(self.cell.job, role.brief, dirs_exist_ok=True)
        role.services = self.services
        if role.name == "proxy":
            if self.workshop:
                self.workshop.prepare(role.brief)
            write_json(role.brief / "factory.json", self.services.factory)
            write_json(role.brief / "history.json", self.history)
        return (HERE / (role.name + ".md")).read_text()

    def engineer(self, role, path, data):
        if self.delivery is not None:
            raise ValueError("Already submitted")
        if path == "/poll":
            number = data["id"]
            if type(number) is not int or number not in self.requests:
                raise ValueError("Unknown request")
            reply = self.requests[number]
            return reply.result() if reply.done() else {"request_id": number, "pending": True}
        if any(not item.done() for item in self.requests.values()):
            raise ValueError(
                "Finish the open assistance request before requesting help or submitting"
            )
        if path == "/help-request":
            prompt, files = message(data), decode_files(data.get("files", {}))
            number = len(self.requests) + 1
            self.cell.note("assist", "Assistance requested", f"Request {number}")
            reply = self.worker.submit(self.help, role, number, prompt, files)
            self.requests[number] = reply
            if data.get("background"):
                return {"request_id": number, "pending": True}
            return reply.result()
        if path == "/submit":
            ids = freeze(self.root / "delivery", data["files"], data["report"])
            handoff = {
                "time_ns": time.time_ns(),
                "layout": dict(self.cell.layout),
                "files": ids,
                "services": self.services.snapshot(),
            }
            if self.workshop:
                handoff["station"] = self.workshop.freeze(self.root, handoff["layout"])
            self.delivery = handoff
            write_json(self.root / "handoff.json", handoff)
            self.cell.note("finish", "Handoff", "Program frozen")
            role.completed.set()
            return {"accepted": True}
        raise ValueError("Unsupported engineering operation")

    def help(self, engineer, number, prompt, files):
        folder = self.root / "assistance" / f"{number:03d}"
        start = time.time_ns()
        deadline = min(self.deadline, time.monotonic() + self.proxy_seconds)
        proxy = Role(
            "proxy",
            folder,
            self.provider,
            deadline,
            self.cell.images["operator"],
            self.reply,
            self.proxy,
            parent=engineer,
        )
        proxy.number = number
        save_files(proxy.brief / "attachments", files)
        request = proxy.brief / "request.txt"
        request.with_suffix(".tmp").write_text(prompt)
        request.with_suffix(".tmp").replace(request)
        if proxy.available():
            operator_view(self.cell, proxy.brief / "view.png")
        if proxy.available():
            status = proxy.run(self.prepare(proxy))
        else:
            status = {"reason": proxy.stop_reason()}
            write_json(folder / "status.json", status)
        reply = folder / "reply.json"
        if reply.is_file():
            result = json.loads(reply.read_text())
        else:
            result = {"decision": "no_response", "reason": status["reason"]}
        write_json(folder / "interval.json", {"requested_ns": start, "returned_ns": time.time_ns()})
        self.history.append({"id": number, "request": prompt, "response": dict(result)})
        self.cell.note("assist", "Assistance returned", f"Request {number} {result['decision']}")
        result.update(services=self.services.totals(), request_id=number, pending=False)
        if result.get("files"):
            result["returned"] = {
                key: base64.b64encode((folder / "returned" / key).read_bytes()).decode()
                for key in result["files"]
            }
        return result

    def charge(self, role, action, priced):
        self.services.record(role.number, action, priced)
        write_json(self.root / "services.json", self.services.snapshot())

    def onsite(self, role, data):
        """Delegated work can operate devices through the public SDK from a separate client."""
        remaining = role.deadline - time.monotonic()
        if remaining < 5:
            raise ValueError("Not enough time for an on-site program")
        priced = self.services.prepare(data["bill"], performed=True)
        files = decode_files(data["files"])
        if "main.py" not in files:
            raise ValueError("Include main.py")
        job = role.root / f"onsite-{time.time_ns()}"
        save_files(job / "program", files)
        write_json(job / "bill.json", priced)
        self.charge(role, "onsite", priced)
        self.cell.note("assist", "On-site work", f"Request {role.number}")
        result = run_offline(self.cell, job / "program", timeout=max(1, remaining - 3), onsite=job)
        write_json(job / "result.json", result)
        return {
            **result,
            "bill": priced,
            "output": (job / "production.log").read_text(errors="replace")[-16000:],
        }

    def reply(self, role, path, data):
        if path == "/onsite":
            return self.onsite(role, data)
        if path != "/reply":
            raise ValueError("Expected a reply or an on-site program")
        decision = data["decision"]
        if decision not in ("approved", "partial", "clarify", "declined"):
            raise ValueError("Unknown decision")
        source = data.get("station")
        restock = data.get("restock", False)
        approved = decision in ("approved", "partial")
        if type(restock) is not bool or restock and source is not None:
            raise ValueError("Apply a source change or restock, one at a time")
        returned = decode_files(data.get("files", {}))
        work = bool(returned) or source is not None or restock
        if work and not approved:
            raise ValueError("Action requires approval")
        bill = data.get("bill", {})
        performed = work or (approved and not (isinstance(bill, dict) and "quote" in bill))
        priced = self.services.prepare(bill, performed=performed)
        result = {"message": message(data), "decision": decision, "bill": priced}
        if source is not None or restock:
            if source is not None:
                if not self.workshop:
                    raise ValueError("This task has no editable installation")
                receipt = self.workshop.submit(role, self.cell, source)
            else:
                receipt = self.cell.change({"restock": True})
            if not receipt["accepted"]:
                return {"received": False, "reason": receipt["reason"], "retry": True}
            result.update(
                revision=receipt["revision"],
                downtime_s=receipt["seconds"],
                change="restock" if restock else "installation",
            )
        if returned:
            save_files(role.root / "returned", returned)
            result["files"] = manifest(role.root / "returned")
        self.charge(role, "reply", priced)
        write_json(role.root / "reply.json", result)
        role.completed.set()
        return {"received": True}
