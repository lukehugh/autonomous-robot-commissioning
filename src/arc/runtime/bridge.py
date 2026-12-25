"""One private Unix HTTP endpoint per running role. Restricted, one-way model routing."""

import json
import logging
import socketserver
import tempfile
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from .budget import Exhausted

MAX_BODY = 48 * 1024**2


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_json(self, status, data):
        body = json.dumps(data, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.connection.settimeout(90)
        try:
            length = int(self.headers.get("Content-Length", "-1"))
            if not 0 <= length <= MAX_BODY:
                return self.send_json(413, {"error": "Request size limit"})
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("Expected object")
            if self.path == "/v1/chat/completions":
                return self.chat(data)
            result = self.server.role.route(self.path, data)
            self.send_json(200, result)
        except ValueError as err:
            self.send_json(400, {"error": str(err)[:200]})
        except (TypeError, KeyError, RecursionError):
            self.send_json(400, {"error": "Invalid request, file, or task state"})
        except Exhausted:
            self.send_json(403, {"error": {"message": "Experiment budget exhausted"}})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except Exception as err:
            self.server.role.fault = type(err).__name__
            self.send_json(502, {"error": {"message": "Experiment service unavailable"}})

    def chat(self, payload):
        role = self.server.role
        if (
            role.provider is None
            or not role.available()
            or not role.model_lock.acquire(blocking=False)
        ):
            raise ValueError("Model call not available")
        try:
            iterator = role.provider.stream(role.name, payload)
            try:
                first = next(iterator)
            except ValueError:
                raise ValueError("Invalid model request or provider response") from None
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            try:
                self.wfile.write(first)
                for row in iterator:
                    self.wfile.write(row)
            except (BrokenPipeError, ConnectionResetError):
                # The upstream may already be generating billable tokens. Reconcile on EOF.
                for _ in iterator:
                    pass
            except Exception as err:
                role.fault = type(err).__name__
        finally:
            role.model_lock.release()


class PrivateServer(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def handle_error(self, *_):
        logging.warning("Bridge client disconnected")


@contextmanager
def bridge(role):
    with tempfile.TemporaryDirectory(prefix="arc-") as parent:
        # Host access is restricted by the 0700 private parent. The inner directory
        # alone is mounted read-only in this role container.
        directory = Path(parent) / "bridge"
        directory.mkdir()
        directory.chmod(0o711)
        path = directory / "rpc.sock"
        with PrivateServer(str(path), Handler) as server:
            path.chmod(0o666)
            server.role = role
            thread = threading.Thread(target=server.serve_forever, args=(0.1,), daemon=True)
            thread.start()
            try:
                yield directory
            finally:
                role.closed = True
                server.shutdown()
                thread.join(timeout=3)
