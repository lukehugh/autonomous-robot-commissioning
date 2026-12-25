"""An offline document or a loopback, read-only live view of the exact same data."""

import base64
import gzip
import json
import os
import secrets
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

from .data import Reader

STATIC = Path(__file__).parent / "static"


def packed(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def document(data=None):
    template = gzip.decompress((STATIC / "player.html.gz").read_bytes())
    panda = base64.b64encode((STATIC / "panda.json.gz").read_bytes())
    live = data is None
    recording = b"" if live else base64.b64encode(gzip.compress(packed(data), mtime=0))
    return (
        template.replace(b"__ARC_PANDA__", panda)
        .replace(b"__ARC_REPLAY__", recording)
        .replace(b"__ARC_CONNECT__", b"'self'" if live else b"'none'")
    )


def export(runs, output: Path, *, include_agent=True, include_thinking=True):
    """Export the same conversation as the local viewer unless explicitly excluded."""
    if isinstance(runs, Path):
        runs = [runs]
    data = [
        Reader(run, include_agent=include_agent, include_thinking=include_thinking).poll()
        for run in runs
    ]
    if any(not any(c["scenes"] for c in item["clips"]) for item in data):
        raise ValueError("Each run needs at least one recorded frame")
    page = document(data)
    conversations = [clip["agent"] for item in data for clip in item["clips"] if clip.get("agent")]
    if conversations:
        print("Includes private conversation data. Review before sharing or use --exclude-agent.")
        if any(row["kind"] == "thinking" for rows in conversations for row in rows):
            print("Includes participant reasoning text. Omit it with --exclude-thinking.")
    mode = 0o600 if conversations else 0o666
    with open(output, "xb", opener=lambda path, flags: os.open(path, flags, mode)) as f:
        f.write(page)
    print(f"Standalone replay  {output}  ({len(page) / 1e6:.2f} MB)")


class Viewer(ThreadingHTTPServer):
    def __init__(self, root, port, *, include_agent=True, include_thinking=True):
        self.reader = Reader(root, include_agent=include_agent, include_thinking=include_thinking)
        self.token = secrets.token_urlsafe(24) if self.reader.conversation else ""
        self.page = document()
        self.lock = threading.Lock()
        super().__init__(("127.0.0.1", port), Handler)

    def wait(self):
        print("Press Ctrl+C to close the viewer.", flush=True)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.headers.get("Host") not in {
            f"127.0.0.1:{self.server.server_port}",
            f"localhost:{self.server.server_port}",
        }:
            return self.send_error(403)
        try:
            path, _, query = self.path.partition("?")
            if path == "/":
                body, mime = self.server.page, "text/html"
            elif path == "/changes":
                if self.server.token and self.headers.get("X-ARC-View") != self.server.token:
                    return self.send_error(403)
                try:
                    cursor = json.loads(unquote(query) or "{}")
                    if not isinstance(cursor, dict) or any(
                        type(n) is not int or n < 0 for n in cursor.values()
                    ):
                        raise ValueError
                except (ValueError, RecursionError):
                    return self.send_error(400)
                with self.server.lock:
                    body = packed([self.server.reader.poll(cursor)])
                mime = "application/json"
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass


@contextmanager
def watch(root: Path, port: int, *, include_agent=True, include_thinking=True):
    with Viewer(
        root, port, include_agent=include_agent, include_thinking=include_thinking
    ) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            suffix = "#" + server.token if server.token else ""
            print(f"Viewer  http://127.0.0.1:{server.server_port}/{suffix}", flush=True)
            yield server
        finally:
            server.shutdown()
            thread.join()
