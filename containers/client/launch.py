"""Launch a participant. No host secret is available in this process."""

import json
import os
import select
import shutil
import socket
import socketserver
import subprocess
import sys
import threading
from pathlib import Path

SOCKET = "/bridge/rpc.sock"


class Relay(socketserver.BaseRequestHandler):
    def handle(self):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as remote:
            remote.connect(SOCKET)
            incoming = self.request
            while True:
                ready, _, _ = select.select([incoming, remote], [], [], 240)
                if not ready:
                    return
                for stream in ready:
                    block = stream.recv(65536)
                    if not block:
                        return
                    (remote if stream is incoming else incoming).sendall(block)


def pi():
    root = Path.home() / ".pi/agent"
    root.mkdir(parents=True, exist_ok=True)
    model = os.environ["ARC_MODEL"]
    metered = os.environ["ARC_MODEL_PROFILE"] == "deepseek"
    spec = {
        "id": model,
        "name": model,
        "reasoning": metered,
        "input": ["text", "image"],
        "contextWindow": 1_000_000 if metered else 128_000,
        "maxTokens": 65536 if metered else 8192,
        "compat": {
            "supportsStore": False,
            "maxTokensField": "max_tokens",
            "supportsDeveloperRole": False,
            "supportsUsageInStreaming": metered,
        },
    }
    if metered:
        spec["compat"].update(
            thinkingFormat="deepseek",
            supportsReasoningEffort=True,
            requiresReasoningContentOnAssistantMessages=True,
        )
    config = {
        "providers": {
            "arc": {
                "baseUrl": os.environ["ARC_BASE_URL"],
                "api": "openai-completions",
                "apiKey": "local-bridge",
                "models": [spec],
            }
        }
    }
    (root / "models.json").write_text(json.dumps(config))
    (root / "settings.json").write_text(json.dumps({"retry": {"enabled": False}}))
    prompt = Path("/brief/assignment.md").read_text()
    args = [
        "pi",
        "--mode",
        "json",
        "--print",
        "--model",
        "arc/" + model,
        "--thinking",
        "high" if metered else "off",
        "--no-session",
        "--no-extensions",
        "--no-mcp",
        "--no-prompt-templates",
        "--no-skills",
        "--no-context-files",
        "--no-themes",
        "--no-approve",
        "--tools",
        "read,bash,edit,write",
        prompt,
    ]
    return subprocess.call(args)


def main():
    if Path("/brief/station").is_dir():
        shutil.copytree("/brief/station", "/work/station")
    Path.home().mkdir(parents=True, exist_ok=True)
    with socketserver.ThreadingTCPServer(("127.0.0.1", 8219), Relay) as relay:
        relay.daemon_threads = True
        threading.Thread(target=relay.serve_forever, daemon=True).start()
        actor = os.environ["ARC_ACTOR"]
        if actor == "pi":
            return pi()
        if actor == "human":
            threading.Event().wait()
        if actor == "python":
            return subprocess.call([sys.executable, "/agent/main.py"])
        raise ValueError("Use your own ENTRYPOINT in a custom agent image")


if __name__ == "__main__":
    raise SystemExit(main())
