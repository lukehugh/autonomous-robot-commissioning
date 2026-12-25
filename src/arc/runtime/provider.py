"""Restricted host-side streaming gateway. No credential enters a role container."""

import gzip
import json
import os
import re
import time
from pathlib import Path

import httpx

from .budget import OUTPUT_CEILING, PROJECT_LIMIT, USD, Ledger

MODEL = "deepseek-flash"
ENDPOINT = "https://api.deepseek.com/chat/completions"
KEY_FILE = Path(
    os.environ.get("ARC_DEEPSEEK_KEY_FILE", "~/.config/arc/api_keys/deepseek")
).expanduser()


def private_key(path):
    if (
        not path.is_file()
        or path.stat().st_mode & 0o077
        or path.stat().st_uid != os.getuid()
        or path.is_symlink()
    ):
        raise PermissionError(f"Expected a private, user-owned key file at {path}")
    secret = path.read_text().strip()
    if not secret or not secret.isascii() or not secret.isprintable() or " " in secret:
        raise ValueError("Expected a single bearer token")
    return secret


def read_key():
    secret = private_key(KEY_FILE)
    if not re.fullmatch("sk-[A-Za-z0-9_-]+", secret):
        raise ValueError("Expected one raw DeepSeek key")
    return secret


def chat_request(payload, model):
    if not isinstance(payload, dict) or payload.get("model") != model:
        raise ValueError("Unsupported model")
    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages:
        raise ValueError("Expected chat messages")
    for message in messages:
        if not isinstance(message, dict) or message.get("role") not in (
            "system",
            "assistant",
            "user",
            "tool",
        ):
            raise ValueError("Invalid message role")
        content = message.get("content")
        if not isinstance(content, str) and content is not None:
            if not isinstance(content, list):
                raise ValueError("Invalid content")
            for item in content:
                if not isinstance(item, dict):
                    raise ValueError("Invalid content block")
                if item.get("type") == "text" and isinstance(item.get("text"), str):
                    continue
                source = item.get("image_url")
                if (
                    item.get("type") != "image_url"
                    or not isinstance(source, dict)
                    or not isinstance(source.get("url"), str)
                    or not source["url"].startswith(
                        (
                            "data:image/png;base64,",
                            "data:image/jpeg;base64,",
                            "data:image/webp;base64,",
                        )
                    )
                ):
                    raise ValueError("Only inline images supported")
    tools = payload.get("tools", [])
    if not isinstance(tools, list) or not all(
        isinstance(t, dict) and t.get("type") == "function" for t in tools
    ):
        raise ValueError("Only local function tools allowed")
    # Construct the complete outgoing envelope here. Ignore user-supplied endpoint,
    # headers, sampling options, remote tools and number of completions.
    params = {"model": model, "messages": messages, "stream": True}
    if tools:
        params["tools"] = tools
    return params


def prepare(payload, *, output_limit=OUTPUT_CEILING):
    return {
        **chat_request(payload, MODEL),
        "max_tokens": output_limit,
        "thinking": {"type": "enabled"},
        "reasoning_effort": "high",
        "stream_options": {"include_usage": True},
    }


class Provider:
    models = dict.fromkeys(("engineer", "proxy"), MODEL)
    profile = "deepseek"

    def __init__(
        self,
        run,
        root: Path,
        *,
        limit: int,
        max_calls: int,
        project_limit=PROJECT_LIMIT,
        output_limit=OUTPUT_CEILING,
    ):
        self.run = run
        self.root = root
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.limit = limit
        self.max_calls = max_calls
        self.ledger = Ledger(project_limit=project_limit, output_limit=output_limit)
        self._key = read_key()

    def status(self):
        totals = self.ledger.totals(self.run)
        return {
            "calls_left": self.max_calls - totals["calls"],
            "run_ceiling_usd": self.limit / USD,
            "request_reserve_usd": self.ledger.reservation / USD,
            **totals,
        }

    def stream(self, role, request):
        """Yield complete SSE lines. Retain the full reservation on any ambiguous failure."""
        payload = prepare(request, output_limit=self.ledger.output_limit)
        ticket = self.ledger.reserve(self.run, role, self.limit, self.max_calls)
        directory = self.root / ticket
        directory.mkdir(mode=0o700)
        with gzip.open(directory / "request.json.gz", "wt") as saved:
            json.dump(payload, saved, ensure_ascii=False)
        meta = {
            "ticket": ticket,
            "role": role,
            "started_ns": time.time_ns(),
            "model": MODEL,
            "output_limit": self.ledger.output_limit,
            "thinking_chars": 0,
        }
        usage = None
        try:
            with httpx.Client(
                timeout=httpx.Timeout(180, connect=10), trust_env=False, follow_redirects=False
            ) as client:
                headers = {"Authorization": "Bearer " + self._key}
                with client.stream("POST", ENDPOINT, json=payload, headers=headers) as response:
                    meta["status"] = response.status_code
                    if response.status_code != 200:
                        # Do not forward provider errors that could include headers or inputs.
                        try:
                            code = json.loads(response.read()).get("error", {}).get("code", "")
                            if isinstance(code, str) and re.fullmatch("[a-z_0-9]+", code):
                                meta["error_code"] = code
                        except (ValueError, AttributeError):
                            pass
                        raise RuntimeError(f"Upstream returned HTTP {response.status_code}")
                    done = False
                    with gzip.open(directory / "response.sse.gz", "wt") as output:
                        for line in response.iter_lines():
                            output.write(line + "\n")
                            if line.startswith("data:"):
                                value = line[5:].strip()
                                if value == "[DONE]":
                                    done = True
                                else:
                                    packet = json.loads(value)
                                    if packet.get("usage"):
                                        usage = packet["usage"]
                                    if "model" in packet:
                                        meta["returned_model"] = packet["model"]
                                    for choice in packet.get("choices", []):
                                        delta = choice.get("delta", {})
                                        meta["thinking_chars"] += len(
                                            delta.get("reasoning_content") or ""
                                        )
                                        if choice.get("finish_reason"):
                                            meta["finish"] = choice["finish_reason"]
                            if not done:
                                yield (line + "\n").encode()
                    if not done or not usage:
                        raise RuntimeError("Incomplete response or missing usage")
                    meta["usage"] = usage
                    meta["ceiling_usd"] = self.ledger.settle(ticket, usage) / USD
                    yield b"data: [DONE]\n\n"
        finally:
            meta["ended_ns"] = time.time_ns()
            (directory / "meta.json").write_text(json.dumps(meta, indent=2))
