"""The host selects the service and model. Participants see only a local interface."""

import runpy
import threading
import uuid
from urllib.parse import urlsplit

import httpx

from .budget import EXTENDED_OUTPUT, RUN_USD, USD, Exhausted, reservation
from .provider import Provider, chat_request, private_key


def validate(args):
    if args.key_file and not args.base_url:
        raise ValueError("--key-file requires --base-url")
    if args.api_usd is not None and not args.deepseek:
        raise ValueError("--api-usd is available only with --deepseek")
    if args.deepseek and args.api_usd is not None:
        minimum = reservation(EXTENDED_OUTPUT) / USD
        if args.api_usd < minimum:
            raise ValueError(
                f"Set --api-usd to at least {minimum} for the first DeepSeek request. "
                "ARC reserves this amount, then charges the reported token usage."
            )
    if args.base_url and not args.model:
        raise ValueError("Specify --model for the selected --base-url")
    if (args.model or args.proxy_model) and not (args.base_url or args.gateway):
        raise ValueError("Choose --base-url or --gateway when setting a model")
    if "pi" in (args.engineer, args.proxy) and not (args.base_url or args.gateway or args.deepseek):
        raise ValueError(
            "Pi needs an explicit model service. Use --base-url with --model, --gateway or --deepseek."
        )
    for name in (args.model, args.proxy_model):
        if name is not None and (
            not name or not name.isprintable() or name.strip() != name or name.startswith("-")
        ):
            raise ValueError("Invalid model name")


class Adapter:
    profile = "chat"

    def __init__(self, path, models):
        module = runpy.run_path(str(path))
        if not callable(module.get("stream")):
            raise ValueError("The adapter must define stream(role, payload)")
        self.stream = module["stream"]
        self.status = module.get("status", dict)
        self.models = models


class ChatGateway:
    profile = "chat"

    def __init__(self, base_url, models, key_file, calls):
        parsed = urlsplit(base_url)
        local = parsed.hostname in ("localhost", "127.0.0.1", "::1")
        if (
            not parsed.hostname
            or parsed.username is not None
            or parsed.query
            or parsed.fragment
            or not (parsed.scheme == "https" or (local and parsed.scheme == "http"))
        ):
            raise ValueError(
                "Use an HTTPS base URL or HTTP loopback without credentials or query parameters"
            )
        self.endpoint = base_url.rstrip("/") + "/chat/completions"
        self.models = models
        self._key = private_key(key_file.expanduser()) if key_file else None
        self.limit = calls
        self.lock = threading.Lock()
        self.calls = 0

    def status(self):
        with self.lock:
            return {"calls": self.calls, "calls_left": self.limit - self.calls}

    def stream(self, role, payload):
        request = chat_request(payload, self.models[role])
        with self.lock:
            if self.calls >= self.limit:
                raise Exhausted("Call budget exhausted")
            self.calls += 1
        headers = {"Authorization": "Bearer " + self._key} if self._key else {}
        with httpx.Client(
            timeout=httpx.Timeout(180, connect=10), trust_env=False, follow_redirects=False
        ) as client:
            with client.stream("POST", self.endpoint, headers=headers, json=request) as response:
                if response.status_code != 200 or "text/event-stream" not in response.headers.get(
                    "content-type", ""
                ):
                    raise RuntimeError(
                        f"Expected a streaming response, received HTTP {response.status_code}"
                    )
                for line in response.iter_lines():
                    yield (line + "\n").encode()


def connect(args, root):
    model = args.model or "arc"
    models = {"engineer": model, "proxy": args.proxy_model or model}
    if args.gateway:
        return Adapter(args.gateway, models)
    if args.base_url:
        return ChatGateway(args.base_url, models, args.key_file, args.calls)
    if args.deepseek:
        return Provider(
            uuid.uuid4().hex,
            root / "private",
            limit=round((RUN_USD if args.api_usd is None else args.api_usd) * USD),
            max_calls=args.calls,
            project_limit=None,
            output_limit=EXTENDED_OUTPUT,
        )
    return None
