"""Versioned, simulator-independent device calls. One outstanding request per client."""

import threading
import uuid
from typing import Any

import msgpack
import zmq

VERSION = 1
MAX_REQUEST = 64 * 1024
MAX_RESPONSE = 32 * 1024 * 1024


class DeviceError(RuntimeError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"{code}: {message}")


class Transport:
    def __init__(self, address: str, timeout: float):
        self.address = address if address.startswith("tcp://") else f"tcp://{address}"
        if not 0 < timeout <= 600:
            raise ValueError("Expected timeout in (0, 600] seconds")
        self.timeout_ms = max(1, round(timeout * 1000))
        self._lock = threading.Lock()
        self._socket = None
        self._closed = False

    def _connect(self):
        sock = zmq.Context.instance().socket(zmq.REQ)
        sock.linger = 0
        sock.rcvtimeo = sock.sndtimeo = self.timeout_ms
        sock.maxmsgsize = MAX_RESPONSE
        sock.connect(self.address)
        self._socket = sock

    def _disconnect(self):
        if self._socket is not None:
            self._socket.close()
            self._socket = None

    def close(self):
        with self._lock:
            self._closed = True
            self._disconnect()

    def call(self, device: str, method: str, **params) -> Any:
        uid = uuid.uuid4().hex
        request = msgpack.packb(
            {"v": VERSION, "id": uid, "device": device, "method": method, "params": params}
        )
        if len(request) > MAX_REQUEST:
            raise ValueError("Request too large")
        with self._lock:
            if self._closed:
                raise RuntimeError("Client is closed")
            if self._socket is None:
                self._connect()
            try:
                self._socket.send(request)
                reply = msgpack.unpackb(self._socket.recv())
            except zmq.Again as exc:
                # A timed out command may have executed. Never retry it automatically.
                self._disconnect()
                raise TimeoutError(
                    f"{method} timed out, check device state before retrying"
                ) from exc
            except Exception:
                self._disconnect()
                raise
        if reply.get("v") != VERSION or reply.get("id") != uid:
            raise DeviceError("protocol", "Unexpected reply")
        if "error" in reply:
            raise DeviceError(**reply["error"])
        return reply["result"]
