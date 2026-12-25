"""Model routing, role separation and tool events without external services."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from arc.cli import parser, start
from arc.runtime import provider
from arc.runtime.budget import EXTENDED_OUTPUT, USD, Exhausted, Ledger, reservation
from arc.runtime.gateway import ChatGateway, connect, validate
from arc.viewer.data import Reader


def options(*args):
    return parser().parse_args(["run", "spell-it", "--engineer", "pi", *args])


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--model", "other"],
        ["--base-url", "http://localhost"],
        ["--deepseek", "--model", "other"],
        ["--key-file", "token", "--gateway", "test.py"],
        ["--base-url", "http://localhost", "--model", "my-model", "--api-usd", "10"],
    ],
)
def test_explicit_model_selection(args):
    with pytest.raises(ValueError):
        validate(options(*args))


def test_unfunded_request_stops_before_creating_a_run(tmp_path):
    target = tmp_path / "empty"
    with pytest.raises(ValueError, match="at least 0.4086432"):
        start(options("--deepseek", "--api-usd", "0.1", "--out", str(target)))
    assert not target.exists()
    validate(options("--deepseek", "--api-usd", str(reservation(EXTENDED_OUTPUT) / USD)))


def test_compatible_gateway(tmp_path, monkeypatch):
    key = tmp_path / "api-token"
    key.write_text("example-token")
    key.chmod(0o600)
    args = options(
        "--base-url",
        "https://example.test/v1/",
        "--key-file",
        str(key),
        "--model",
        "primary",
        "--proxy-model",
        "secondary",
        "--calls",
        "1",
    )
    validate(args)
    service = connect(args, tmp_path)
    assert service.models == {"engineer": "primary", "proxy": "secondary"}
    real_client = httpx.Client

    def reply(request):
        assert str(request.url) == "https://example.test/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer example-token"
        assert set(json.loads(request.content)) == {"messages", "model", "stream"}
        return httpx.Response(
            200, text="data: [DONE]\n\n", headers={"Content-Type": "text/event-stream"}
        )

    monkeypatch.setattr(
        httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(reply), **kw)
    )
    payload = {
        "model": "secondary",
        "messages": [{"role": "user", "content": "Hi"}],
        "n": 50,
        "headers": {"Authorization": "bad"},
    }
    with pytest.raises(ValueError):
        list(service.stream("engineer", payload))
    assert b"".join(service.stream("proxy", payload)) == b"data: [DONE]\n\n"
    with pytest.raises(Exhausted):
        list(service.stream("proxy", payload))
    assert service.status() == {"calls": 1, "calls_left": 0}
    key.chmod(0o644)
    with pytest.raises(PermissionError):
        connect(args, tmp_path)


@pytest.mark.parametrize(
    "base",
    ["http://example.test", "https://user:secret@host/api", "https://host?token=test", "local"],
)
def test_gateway_address(base):
    with pytest.raises(ValueError):
        ChatGateway(base, {}, None, 1)


@pytest.mark.docker
@pytest.mark.parametrize("metered", [False, True])
def test_two_participants_use_an_independent_local_model_service(tmp_path, monkeypatch, metered):
    calls = []
    commands = [
        'commission help-request --message "Is a spare camera available?"',
        'commission reply --decision declined --message "No spare in stock."',
        'mkdir delivery && echo pass > delivery/main.py && echo "Test handoff" > report && commission submit --program delivery --report report',
    ]

    class LocalService(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            model = body["model"]
            n = len(calls)
            calls.append(model)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            if n >= len(commands):
                self.wfile.write(b"data: [DONE]\n\n")
                return
            call = {
                "index": 0,
                "type": "function",
                "id": f"call{n}",
                "function": {"name": "bash", "arguments": json.dumps({"command": commands[n]})},
            }
            notes = (
                [{"role": "assistant", "reasoning_content": "Participant note."}] if metered else []
            )
            for delta in [
                *notes,
                {"role": "assistant", "content": "I will check the equipment."},
                {"tool_calls": [call]},
                {},
            ]:
                packet = {
                    "id": f"response{n}",
                    "object": "chat.completion.chunk",
                    "created": 1,
                    "model": model,
                    "choices": [
                        {
                            "index": 0,
                            "delta": delta,
                            "finish_reason": None if delta else "tool_calls",
                        }
                    ],
                }
                if not delta:
                    packet["usage"] = {
                        "prompt_tokens": 20,
                        "completion_tokens": 12,
                        "total_tokens": 32,
                    }
                self.wfile.write(("data: " + json.dumps(packet) + "\n\n").encode())
            self.wfile.write(b"data: [DONE]\n\n")

    run = tmp_path / "pair"
    with ThreadingHTTPServer(("127.0.0.1", 0), LocalService) as service:
        thread = threading.Thread(target=service.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{service.server_port}/v1"
            monkeypatch.setattr(provider, "ENDPOINT", base + "/chat/completions")
            monkeypatch.setattr(provider, "read_key", lambda: "placeholder")
            monkeypatch.setattr(
                provider, "Ledger", lambda **kw: Ledger(tmp_path / "mock.sqlite3", **kw)
            )
            config = (
                ["--deepseek"]
                if metered
                else [
                    "--model",
                    "one",
                    "--proxy-model",
                    "two",
                    "--base-url",
                    base,
                ]
            )
            args = parser().parse_args(
                [
                    "run",
                    "pick-and-place",
                    "--engineer",
                    "pi",
                    "--proxy",
                    "pi",
                    *config,
                    "--calls",
                    "3",
                    "--seconds",
                    "35",
                    "--trials",
                    "1",
                    "--out",
                    str(run),
                ]
            )
            assert not start(args)  # The submitted no-op fails inspection.
        finally:
            service.shutdown()
            thread.join()
    assert calls == ([provider.MODEL] * 3 if metered else ["one", "two", "one"])
    result = json.loads((run / "result.json").read_text())
    assert result["trials"] == 1 and result["model"]["calls"] == 3
    if metered:
        assert result["model"]["unsettled"] == 0
        assert result["model"]["request_reserve_usd"] == 0.4086432
        assert result["model"]["run_ceiling_usd"] == 2.25
    public = Reader(run).poll()
    assert public["result"]["model_calls"] == 3
    assert public["result"]["service_usd"] == result["service"]["spent_usd"]
    if metered:
        assert public["result"]["model_ceiling_usd"] == result["model"]["ceiling_usd"]
    else:
        assert "model_ceiling_usd" not in public["result"]
    assert "agent" not in public["clips"][0]
    data = Reader(run, include_agent=True).poll()
    dev, trial = data["clips"]
    assert "agent" not in trial
    events = dev["agent"]
    assert {r["role"] for r in events if r["kind"] == "tool"} == {"engineer", "proxy"}
    assert {"report", "request", "reply", "message", "result"}.issubset({r["kind"] for r in events})
    assert any(r.get("text") == "I will check the equipment." for r in events)
    assert "Participant note." not in json.dumps(events)
    private = Reader(run, include_agent=True, include_thinking=True).poll()
    notes = [e for e in private["clips"][0]["agent"] if e["kind"] == "thinking"]
    assert len(notes) == (3 if metered else 0)
    if metered:
        assert {e["role"] for e in notes} == {"engineer", "proxy"}
        assert all(e["text"] == "Participant note." and e["done"] for e in notes)
