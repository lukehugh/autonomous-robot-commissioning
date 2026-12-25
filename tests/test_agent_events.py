"""Visible messages, legacy sessions and private viewer access."""

import gzip
import io
import json

import httpx
import pytest

from arc.benchmark import load_task
from arc.benchmark.experiment import create
from arc.cli import parser, start
from arc.runtime.events import MAX_LINE, AgentLog, PiThinking, event, previous_pi
from arc.sim.record import Journal, snapshot
from arc.viewer import document, export, watch
from arc.viewer.agent import Conversation
from arc.viewer.data import Reader


def test_incremental_participant_output():
    raw, trace = io.BytesIO(), io.BytesIO()
    writer = AgentLog(raw, trace, False)
    line = '{"arc":"message","text":"20 °C"}\n'.encode()
    split = line.index(b"\xc2") + 1
    writer.write(line[:split])
    assert not trace.getvalue()
    writer.write(line[split:])
    assert json.loads(trace.getvalue())["text"] == "20 °C"
    junk = b"x" * (MAX_LINE + 1)
    writer.write(junk)
    writer.write(line + b"not JSON\n{}\n")
    writer.write(b'{"arc":"tool","id":"A","name":"read","text":"manual"}\n')
    writer.write(b'{"arc":"result","id":"A","text":"password=unknown","error":true}\n')
    message, tool, output = map(json.loads, trace.getvalue().splitlines())
    assert raw.getvalue().startswith(line + junk + line)
    assert message["ns"] <= tool["ns"] <= output["ns"]
    assert tool["name"] == "read" and output["text"] == "[redacted]" and output["error"]
    writer.remaining = 1
    writer.write(line)
    assert len(trace.getvalue().splitlines()) == 3


def test_only_visible_messages_and_inline_images():
    def pi(role):
        content = [{"type": "thinking", "thinking": "hidden"}, {"type": "text", "text": "visible"}]
        return event(
            json.dumps({"type": "message_end", "message": {"role": role, "content": content}}), True
        )

    assert pi("assistant") == {"kind": "message", "text": "visible"}
    assert pi("user") == {"kind": "assignment", "text": "visible"}
    assert pi("system") is None and pi("toolResult") is None
    assert event(b'{"arc":"message","text":"\\ud800"}')["text"] == "?"
    assert event('{"arc":"tool","id":null,"name":"test"}') is None
    assert event('{"type":"message_update","delta":"hidden"}', True) is None
    image = {"type": "image", "mimeType": "image/png", "data": "YQ=="}
    parts = [image, dict(image, mimeType="image/svg+xml"), dict(image, data="invalid!")]
    custom = event(json.dumps({"arc": "result", "id": "x", "images": parts}))
    pi_result = event(
        json.dumps({"type": "tool_execution_end", "toolCallId": "x", "result": {"content": parts}}),
        True,
    )
    assert pi_result == custom
    assert custom["images"] == ["data:image/png;base64,YQ=="]


def test_previous_pi_parallel_calls(tmp_path):
    path = tmp_path / "agent.log.gz"
    rows = [{"type": "message_start", "message": {"role": "assistant", "timestamp": 1000}}]
    for key in ("a", "b"):
        rows.append(
            {
                "type": "tool_execution_start",
                "toolName": "read",
                "args": {"path": key},
                "toolCallId": key,
            }
        )
    for ms, key in [(10, "b"), (30, "a")]:
        rows.append(
            {
                "type": "tool_execution_end",
                "durationMs": ms,
                "toolCallId": key,
                "result": {"content": "ok"},
            }
        )
    path.write_bytes(gzip.compress("\n".join(map(json.dumps, rows)).encode()))
    events = list(previous_pi(path))
    assert [row["ns"] // 1_000_000 for row in events] == [1000, 1000, 1000, 1010, 1030]


def test_pi_text_stream_uses_timed_increments_and_masks_split_secrets():
    trace = PiThinking()

    def send(ms, kind, **fields):
        return trace.update(
            {
                "type": "message_update",
                "assistantMessageEvent": {"type": kind, "contentIndex": 0, **fields},
            },
            ms * 1_000_000,
        )

    assert send(10, "thinking_start") is None
    assert send(20, "thinking_delta", delta="A" * 80) is None
    first = send(250, "thinking_delta", delta=" Bearer ")
    assert first["start_ns"] == 10_000_000 and first["text"] and not first["done"]
    second = send(500, "thinking_delta", delta="secret_token\n" + "B" * 100)
    last = send(520, "thinking_end", content="do not duplicate")
    assert first["id"] == second["id"] == last["id"] and last["done"]
    assert first["text"] + second["text"] + last["text"] == "A" * 80 + " [redacted]\n" + "B" * 100
    assert (
        trace.update(
            {
                "type": "message_end",
                "message": {
                    "role": "assistant",
                    "content": [{"type": "thinking", "thinking": "duplicate"}],
                },
            },
            1_000_000_000,
        )
        is None
    )
    assert send(1010, "thinking_start", redacted=True) is None
    assert send(1300, "thinking_delta", delta="unavailable" * 10) is None
    assert send(1500, "thinking_end", content="unavailable") is None


def test_legacy_thinking_is_separate_and_read_only(tmp_path):
    role = tmp_path / "engineering"
    role.mkdir()
    (tmp_path / "commissioning.json").write_text('{"engineer":"pi"}')
    (role / "status.json").write_text("{}")
    message = {
        "role": "assistant",
        "timestamp": 1000,
        "durationMs": 500,
        "content": [
            {"type": "thinking", "thinking": "old text", "thinkingSignature": "do not copy"},
            {"type": "thinking", "redacted": True, "thinking": "do not copy"},
            {"type": "text", "text": "old message"},
        ],
    }
    (role / "agent.log.gz").write_bytes(
        gzip.compress(json.dumps({"type": "message_end", "message": message}).encode())
    )

    def load(private):
        reader = Conversation(tmp_path, include_thinking=private)
        reader.clock({"event": "segment", "wall_ns": 0, "t": 0})
        events = reader.poll(0)
        assert not reader.poll(len(events))
        assert "do not copy" not in json.dumps(events)
        return events

    assert [e["text"] for e in load(False)] == ["old message"]
    thought, message = load(True)
    assert thought["t"] == 1 and thought["until"] == message["t"] == 1.5
    assert thought["text"] == "old text"
    trace = role / "events.jsonl"
    assert not trace.exists()
    trace.write_text('{"ns":1500000000,"kind":"message","text":"newer file"}\n')
    assert [e["text"] for e in load(True)] == ["newer file", "old text"]


def test_clock_freezes_during_rebuild_and_incomplete_line_waits(tmp_path):
    (tmp_path / "commissioning.json").write_text("{}")
    role = tmp_path / "engineering"
    role.mkdir()
    trace = role / "events.jsonl"
    reader = Conversation(tmp_path)
    for kind, wall_s, t in [
        ("segment", 1, 0),
        ("maintenance_begin", 3, 2),
        ("maintenance_end", 8, 2),
        ("shutdown", 9, 3),
    ]:
        reader.clock({"event": kind, "wall_ns": wall_s * 10**9, "t": t})
    assert [reader.time_at(s * 10**9) for s in (0, 2, 5, 8, 10)] == [0, 1, 2, 2, 3]
    trace.write_text('{"ns":8500000000,"kind":"message","text":"done"}')
    assert reader.poll(0) == []
    with trace.open("a") as f:
        f.write("\n")
    assert reader.poll(0)[0]["t"] == 2.5
    assert reader.poll(1) == []
    assert len(reader.poll(0)) == 1


@pytest.fixture
def conversation_run(tmp_path, world):
    root = create(load_task("pick-and-place"), "run", tmp_path / "test")
    (root / "commissioning.json").write_text("{}")
    engineer = root / "engineering"
    engineer.mkdir()
    (engineer / "events.jsonl").write_text(
        '{"ns":1,"kind":"message","text":"private-record"}\n'
        '{"ns":2,"kind":"thinking","text":"private-note","done":true}\n'
    )
    journal = Journal(root / "development" / "world")
    journal.segment(world)
    journal.sample(snapshot(world.model, world.data))
    journal.close(0)
    return root


def test_local_agent_view_requires_token(conversation_run):
    root = conversation_run
    for include, thinking in [(False, False), (True, False), (True, True)]:
        data = Reader(root, include_agent=include, include_thinking=thinking).poll()
        assert ("private-record" in json.dumps(data)) == include
        assert ("private-note" in json.dumps(data)) == thinking
        with (
            watch(root, 0, include_agent=include, include_thinking=thinking) as server,
            httpx.Client(trust_env=False) as client,
        ):
            url = f"http://127.0.0.1:{server.server_port}/changes"
            assert client.get(url).status_code == (403 if include else 200)
            headers = {"X-ARC-View": server.token}
            assert client.get(url, headers=headers).json() == [data]
            assert "private-record" not in client.get(url + '?{"agent":1}', headers=headers).text


def test_pre_usd_recordings_show_converted_totals_and_bills(conversation_run):
    root = conversation_run
    result = {"service": {"spent_cny": 1320}, "model": {"calls": 2, "ceiling_cny": 0.3}}
    (root / "result.json").write_text(json.dumps(result))
    folder = root / "assistance/1"
    (folder / "brief").mkdir(parents=True)
    (folder / "brief/request.txt").write_text("Help")
    bill = {"cost_cny": 1320, "lead_min": 60, "down_min": 30}
    reply = {"message": "OK", "bill": {"incurred": bill}}
    (folder / "reply.json").write_text(json.dumps(reply))
    data = Reader(root, include_agent=True).poll()
    assert data["result"] == {"service_usd": 198, "model_calls": 2, "model_ceiling_usd": 0.045}
    event = next(e for e in data["clips"][0]["agent"] if e["kind"] == "reply")
    assert event["incurred"] == {"cost_usd": 198, "lead_min": 60, "down_min": 30}
    assert json.loads((folder / "reply.json").read_text()) == reply


@pytest.mark.parametrize(
    ("flags", "agent", "thinking"),
    [
        ([], True, True),
        (["--exclude-thinking"], True, False),
        (["--exclude-agent"], False, False),
        (["--exclude-thinking", "--exclude-agent"], False, False),
    ],
)
def test_export_conversation_options(conversation_run, tmp_path, capsys, flags, agent, thinking):
    page = tmp_path / "replay.html"
    args = parser().parse_args(["export", str(conversation_run), *flags, "-o", str(page)])
    assert start(args)
    expected = Reader(conversation_run, include_agent=agent, include_thinking=thinking).poll()
    assert page.read_bytes() == document([expected])
    output = capsys.readouterr().out
    assert ("--exclude-agent" in output) == agent
    assert ("--exclude-thinking" in output) == thinking
    if agent:
        assert page.stat().st_mode & 0o077 == 0


def test_export_defaults_cover_every_run(conversation_run, world, tmp_path):
    demo = create(load_task("pick-and-place"), "demo", tmp_path / "demo")
    journal = Journal(demo / "trial-001" / "world")
    journal.segment(world)
    journal.sample(snapshot(world.model, world.data))
    journal.close(0)
    page = tmp_path / "mixed.html"
    export([demo, conversation_run], page)
    expected = Reader(conversation_run, include_agent=True, include_thinking=True).poll()
    assert page.read_bytes() == document([Reader(demo).poll(), expected])
    assert page.stat().st_mode & 0o077 == 0
