"""Normalize participant stdout for private viewing. Never forward raw model envelopes."""

import gzip
import json
import re
import time
import zlib

MAX_LINE = 4 * 1024**2
MAX_TEXT = 24_000
MAX_THINKING = 128_000
MAX_TRACE = 16 * 1024**2
SECRET = re.compile(
    r"(?i)\b(?:bearer\s+\S+|sk-[\w-]{12,}|(?:api[_-]?key|password|access_token)"
    r"""["']?\s*[:=]\s*["']?[^\s,"']+)"""
)


def clean(text, limit=MAX_TEXT):
    if not isinstance(text, str):
        return ""
    safe = text[:limit].encode("utf-8", "replace").decode()
    return SECRET.sub("[redacted]", safe) + (" … [truncated]" if len(text) > limit else "")


def blocks(content):
    if isinstance(content, str):
        return clean(content), []
    text, images = [], []
    for part in content:
        if part.get("type") == "text":
            text.append(clean(part["text"]))
        elif part.get("type") == "image" and len(images) < 3:
            data, mime = part["data"], part["mimeType"]
            if mime in ("image/png", "image/jpeg", "image/webp") and len(data) <= 1_500_000:
                if re.fullmatch(r"[A-Za-z0-9+/]+={0,2}", data):
                    images.append(f"data:{mime};base64,{data}")
    return clean("\n".join(text)), images


def tool(name, args, key):
    if isinstance(args, dict):
        if set(args) == {"command"} or set(args) == {"path"}:
            args = next(iter(args.values()))
        else:
            args = json.dumps(args, indent=2, ensure_ascii=False)
    return {"kind": "tool", "id": key, "name": clean(name)[:80], "text": clean(args)}


def pi_event(row):
    kind = row.get("type")
    if kind == "message_start" and row["message"]["role"] == "assistant":
        return {"kind": "working"}
    if kind == "message_update":
        update = row.get("assistantMessageEvent", {})
        if update.get("type") == "toolcall_start" and isinstance(update.get("toolName"), str):
            return {"kind": "working", "name": clean(update["toolName"])[:80]}
    if kind == "message_end":
        msg = row["message"]
        if msg["role"] in ("user", "assistant"):
            text, _ = blocks(msg["content"])
            if text:
                return {"kind": "assignment" if msg["role"] == "user" else "message", "text": text}
    if kind == "tool_execution_start":
        return tool(row["toolName"], row["args"], row["toolCallId"])
    if kind == "tool_execution_end":
        text, images = blocks(row["result"]["content"])
        return {
            "kind": "result",
            "id": row["toolCallId"],
            "text": text,
            "images": images,
            "error": row.get("isError") is True,
        }


INVALID = (AttributeError, TypeError, ValueError, KeyError, RecursionError, OverflowError)


def event(line, pi=False):
    """One bad line or an unrelated stdout format must never stop the participant."""
    try:
        row = line if isinstance(line, dict) else json.loads(line)
        if pi:
            item = pi_event(row)
        elif row.get("arc") == "message":
            item = {"kind": "message", "text": clean(row["text"])}
        elif row.get("arc") == "thinking":
            text = clean(row["text"], MAX_THINKING)
            return {"kind": "thinking", "text": text, "done": True} if text else None
        elif row.get("arc") == "tool":
            item = tool(row["name"], row.get("text", ""), row["id"])
        elif row.get("arc") == "result":
            _, images = blocks(row.get("images", []))
            item = {
                "kind": "result",
                "id": row["id"],
                "text": clean(row.get("text", "")),
                "images": images,
                "error": row.get("error") is True,
            }
        else:
            return None
        if item and "id" in item:
            if not isinstance(item["id"], str) or not 1 <= len(item["id"]) <= 160:
                return None
            item["id"] = clean(item["id"])
        return item
    except INVALID:
        return None


def completed_thinking(message):
    """Only text explicitly returned in Pi thinking blocks. Ignore signatures and redactions."""
    if message.get("role") != "assistant" or not isinstance(message.get("content"), list):
        return ""
    return clean(
        "\n\n".join(
            block["thinking"]
            for block in message["content"]
            if isinstance(block, dict)
            and block.get("type") == "thinking"
            and not block.get("redacted")
            and isinstance(block.get("thinking"), str)
        ),
        MAX_THINKING,
    )


class PiThinking:
    """Batch a streamed text block into timed increments, without repeating its full prefix."""

    def __init__(self):
        self.number = 0
        self.active = False
        self.seen = False

    def update(self, row, ns):
        kind = row.get("type")
        if kind == "message_start":
            self.active = self.seen = False
        if kind == "message_end":
            if not self.seen:
                if text := completed_thinking(row["message"]):
                    return {"kind": "thinking", "text": text, "done": True}
            if self.active:
                return self.flush(ns, True)
        if kind != "message_update":
            return
        data = row["assistantMessageEvent"]
        step = data.get("type")
        if step == "thinking_start":
            self.seen = True
            self.active = not data.get("redacted")
            self.number += 1
            self.start = self.last = ns
            self.text = ""
            self.sent = 0
        if not self.active or data.get("redacted"):
            return
        if step == "thinking_delta" and isinstance(data.get("delta"), str):
            self.text += data["delta"][: MAX_THINKING + 1 - len(self.text)]
            if ns - self.last >= 200_000_000:
                return self.flush(ns, False)
        if step == "thinking_end":
            if not self.text and isinstance(data.get("content"), str):
                self.text = data["content"]
            return self.flush(ns, True)

    def flush(self, ns, done):
        # Redact the combined prefix so a credential split between deltas is still masked.
        # Keep its trailing context until more characters or the end of the block arrive.
        text = clean(self.text, MAX_THINKING)
        stop = len(text) if done else max(self.sent, len(text) - 48)
        self.last = ns
        self.active = not done
        if stop == self.sent and (not done or not self.sent):
            return
        item = {
            "kind": "thinking",
            "id": str(self.number),
            "text": text[self.sent : stop],
            "done": done,
        }
        if not self.sent:
            item["start_ns"] = self.start
        self.sent = stop
        return item


class AgentLog:
    """Tee role stdout into the raw archive and bounded, immediately readable JSON lines."""

    def __init__(self, raw, events, pi):
        self.raw, self.events, self.pi = raw, events, pi
        self.pending = b""
        self.remaining = MAX_TRACE
        self.thinking = PiThinking() if pi else None
        self.thinking_left = MAX_TRACE // 4
        self.skip = False

    def record(self, item, ns):
        if not item:
            return
        data = json.dumps({"ns": ns, **item}, separators=(",", ":")).encode() + b"\n"
        if item["kind"] == "thinking":
            # Reserve room for tools, images and the rest of the conversation.
            self.thinking_left -= len(data)
            if self.thinking_left < 0:
                return
        self.remaining -= len(data)
        if self.remaining >= 0:
            self.events.write(data)

    def write(self, chunk):
        self.raw.write(chunk)
        if self.remaining <= 0:
            return
        parts = (self.pending + chunk).split(b"\n")
        self.pending = parts.pop()
        for line in parts:
            if not self.skip and len(line) <= MAX_LINE and line.startswith(b"{"):
                try:
                    row, ns = json.loads(line), time.time_ns()
                    if not isinstance(row, dict):
                        continue
                    if self.thinking and self.thinking_left > 0:
                        self.record(self.thinking.update(row, ns), ns)
                    self.record(event(row, self.pi), ns)
                except INVALID:
                    pass
                if self.remaining <= 0:
                    break
            self.skip = False
        if len(self.pending) > MAX_LINE:
            self.skip = True
            self.pending = b""


def previous_pi(path, *, include_thinking=False):
    """Reconstruct older Pi runs in memory. Timestamps are estimates in the host clock."""
    budget = 128 * 1024**2
    left = MAX_TRACE
    thinking_left = MAX_TRACE // 4
    ns = 0
    started = {}
    try:
        with gzip.open(path, "rb") as stream:
            while budget > 0 and (line := stream.readline(MAX_LINE + 1)):
                budget -= len(line)
                if len(line) > MAX_LINE:
                    break
                try:
                    row = json.loads(line)
                    kind = row.get("type")
                    if kind in ("message_start", "message_end"):
                        m = row["message"]
                        ns = int(m["timestamp"]) * 1_000_000
                        if kind == "message_end" and m["role"] == "assistant":
                            begin = ns
                            ns += max(0, int(m.get("durationMs", 0))) * 1_000_000
                            if include_thinking and (text := completed_thinking(m)):
                                size = len(json.dumps(text))
                                thinking_left -= size
                                if thinking_left >= 0:
                                    left -= size
                                    if left < 0:
                                        break
                                    yield {
                                        "ns": begin,
                                        "until_ns": ns,
                                        "kind": "thinking",
                                        "text": text,
                                        "done": True,
                                    }
                    elif kind == "tool_execution_start":
                        started[row["toolCallId"]] = ns
                    elif kind == "tool_execution_end":
                        start = started.pop(row["toolCallId"], ns)
                        ns = start + int(row.get("durationMs", 0)) * 1_000_000
                    else:
                        continue
                    if item := event(row, pi=True):
                        left -= len(json.dumps(item))
                        if left < 0:
                            break
                        yield {"ns": ns, **item}
                except INVALID:
                    continue
    except (OSError, EOFError, zlib.error):
        return
