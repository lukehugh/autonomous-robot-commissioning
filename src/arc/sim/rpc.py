"""Public endpoint with a bounded mailbox. Socket ownership stays on the I/O thread."""

import logging
import math
import threading
from concurrent.futures import Future, TimeoutError
from dataclasses import dataclass, field
from queue import Empty, Queue

import msgpack
import zmq
from arc_robot_sdk.transport import MAX_REQUEST, VERSION

from .devices import Rejected


def _valid(value, depth=0):
    if depth > 8:
        return False
    if isinstance(value, dict):
        return all(isinstance(k, str) and _valid(v, depth + 1) for k, v in value.items())
    if isinstance(value, list):
        return all(_valid(v, depth + 1) for v in value)
    return type(value) in (str, bool, int, type(None)) or (
        type(value) is float and math.isfinite(value)
    )


@dataclass
class Call:
    id: str
    device: str
    method: str
    params: dict
    result: Future = field(default_factory=Future, init=False)


def decode(raw: bytes) -> Call:
    try:
        msg = msgpack.unpackb(raw, max_map_len=64, max_array_len=1024, max_str_len=4096)
        if (
            not isinstance(msg, dict)
            or msg.pop("v", None) != VERSION
            or set(msg) != {"id", "device", "method", "params"}
            or any(
                not isinstance(msg[k], str) or len(msg[k]) > 128 for k in ("id", "device", "method")
            )
            or not isinstance(msg["params"], dict)
            or not _valid(msg["params"])
        ):
            raise ValueError
        return Call(**msg)
    except (ValueError, TypeError, OverflowError) as exc:
        raise Rejected("protocol", "Invalid request") from exc


class Endpoint:
    def __init__(self, address: str):
        self.address = address
        self.mailbox = Queue(maxsize=1)
        self.stopping = threading.Event()
        self.bound = Future()
        self.thread = threading.Thread(target=self.run, daemon=True, name="rpc")

    def start(self):
        self.thread.start()
        self.address = self.bound.result(timeout=5)

    def run(self):
        try:
            with zmq.Context.instance().socket(zmq.REP) as sock:
                sock.linger = 0
                sock.maxmsgsize = MAX_REQUEST
                sock.rcvhwm = 20
                sock.sndhwm = 2
                sock.sndtimeo = 500
                sock.bind(self.address)
                self.bound.set_result(sock.last_endpoint.decode())
                while not self.stopping.is_set():
                    if not sock.poll(100):
                        continue
                    raw = sock.recv()
                    multiple = sock.rcvmore
                    while sock.rcvmore:
                        sock.recv()
                    reply = {"v": VERSION, "id": None}
                    try:
                        call = decode(b"" if multiple else raw)
                        reply["id"] = call.id
                        self.mailbox.put_nowait(call)
                        while not self.stopping.is_set():
                            try:
                                reply["result"] = call.result.result(timeout=0.1)
                                break
                            except TimeoutError:
                                continue
                    except Rejected as err:
                        reply["error"] = {"code": err.code, "message": str(err)}
                    sock.send(msgpack.packb(reply))
        except Exception as err:
            if not self.bound.done():
                self.bound.set_exception(err)
            else:
                logging.exception("Device endpoint stopped unexpectedly")
            self.stopping.set()

    def dispatch_one(self, world, journal):
        try:
            call = self.mailbox.get_nowait()
        except Empty:
            return
        event = {"id": call.id, "device": call.device, "method": call.method, "params": call.params}
        try:
            result = world.call(call.device, call.method, call.params)
            if call.method == "read" and isinstance(result, dict):
                event["result"] = {k: v for k, v in result.items() if k not in {"rgb", "depth"}}
            else:
                event["result"] = result
            call.result.set_result(result)
        except Rejected as err:
            event["error"] = err.code
            call.result.set_exception(err)
        except Exception:
            logging.exception("Internal device error")
            event["error"] = "internal"
            call.result.set_exception(Rejected("internal", "Device fault"))
        journal.event("call", world.data.time, **event)

    def close(self):
        self.stopping.set()
        self.thread.join(timeout=5)
