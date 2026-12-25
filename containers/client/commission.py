#!/usr/bin/env python3
"""Communication with the commissioning desk. No simulator access."""

import argparse
import base64
import hashlib
import http.client
import json
import socket
from pathlib import Path


class Desk(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(3600)
        self.sock.connect("/bridge/rpc.sock")


def encode(paths):
    files = {}
    size = 0
    for name, path in paths:
        if path.is_symlink() or not path.is_file():
            raise ValueError("Only regular files are accepted")
        size += path.stat().st_size
        if size > 16 * 1024 * 1024 or len(files) >= 128:
            raise ValueError("Limit of 16 MiB or 128 files exceeded")
        files[name] = base64.b64encode(path.read_bytes()).decode("ascii")
    return files


def project(root):
    if not root.is_dir() or root.is_symlink():
        raise ValueError("Expected a directory")
    return encode(
        (str(a.relative_to(root)), a)
        for a in sorted(root.rglob("*"))
        if "__pycache__" not in a.parts and (a.is_symlink() or not a.is_dir())
    )


def receive(result):
    """Store delivery files as plain data for the requester, never execute them."""
    files = result.pop("returned", {})
    if files:
        target = Path("/work/assistance") / f"{int(result['request_id']):03d}"
        target.mkdir(parents=True, exist_ok=False)
        for name, encoded in files.items():
            path = target / name
            payload = base64.b64decode(encoded, validate=True)
            if not path.resolve().is_relative_to(target.resolve()):
                raise ValueError("Invalid attachment")
            if hashlib.sha256(payload).hexdigest() != result["files"][name]:
                raise ValueError("Attachment digest mismatch")
            path.parent.mkdir(exist_ok=True, parents=True)
            with path.open("xb") as file:
                file.write(payload)
        result["directory"] = str(target)
    return result


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("status")
    help_request = sub.add_parser("help-request")
    help_request.add_argument("--message", required=True)
    help_request.add_argument("--attach", type=Path, action="append", default=[])
    help_request.add_argument("--background", action="store_true")
    poll = sub.add_parser("poll")
    poll.add_argument("id", type=int)
    submit = sub.add_parser("submit")
    submit.add_argument("--program", type=Path, required=True)
    submit.add_argument("--report", type=Path, required=True)
    reply = sub.add_parser("reply")
    reply.add_argument("--message", required=True)
    reply.add_argument(
        "--decision", choices=["approved", "partial", "clarify", "declined"], required=True
    )
    reply.add_argument("--bill", type=Path)
    reply.add_argument("--files", type=Path)
    change = reply.add_mutually_exclusive_group()
    change.add_argument("--restock", action="store_true")
    change.add_argument("--station", type=Path)
    onsite = sub.add_parser("onsite")
    onsite.add_argument("--program", type=Path, required=True)
    onsite.add_argument("--bill", type=Path, required=True)
    args = p.parse_args()
    payload = {}
    if args.action == "help-request":
        payload = {
            "message": args.message,
            "files": encode((a.name, a) for a in args.attach),
            "background": args.background,
        }
    if args.action == "poll":
        payload = {"id": args.id}
    if args.action == "submit":
        payload = {"files": project(args.program), "report": args.report.read_text()}
    if args.action == "onsite":
        payload = {"files": project(args.program), "bill": json.loads(args.bill.read_text())}
    if args.action == "reply":
        payload = {
            "message": args.message,
            "decision": args.decision,
            "restock": args.restock,
        }
        if args.station:
            payload["station"] = project(args.station)
        if args.files:
            payload["files"] = project(args.files)
        if args.bill:
            payload["bill"] = json.loads(args.bill.read_text())
    conn = Desk("localhost")
    try:
        conn.request(
            "POST", "/" + args.action, json.dumps(payload), {"Content-Type": "application/json"}
        )
        response = conn.getresponse()
        data = response.read().decode()
        if args.action in {"help-request", "poll"} and response.status == 200:
            data = json.dumps(receive(json.loads(data)), ensure_ascii=False)
        print(data)
        return int(response.status != 200 or json.loads(data).get("received") is False)
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
