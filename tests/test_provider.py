"""The cost/credential boundary is tested with in-memory HTTP, without issuing API requests."""

import gzip
import json

import httpx
import pytest

from arc.runtime import provider
from arc.runtime.budget import RESERVE, USD, Exhausted, Ledger


@pytest.fixture
def fake_service(tmp_path, monkeypatch):
    real = httpx.Client
    record = {}
    secret = "private-test-value"
    monkeypatch.setattr(provider, "Ledger", lambda **kw: Ledger(tmp_path / "demo.db", **kw))
    monkeypatch.setattr(provider, "read_key", lambda: secret)

    def handler(request):
        assert request.method == "POST" and str(request.url) == provider.ENDPOINT
        assert request.headers["Authorization"] == "Bearer " + secret
        record["request"] = json.loads(request.content)
        return record["response"]

    def create_client(**kw):
        assert kw["trust_env"] is False and kw["follow_redirects"] is False
        return real(transport=httpx.MockTransport(handler), **kw)

    monkeypatch.setattr(provider.httpx, "Client", create_client)
    backend = provider.Provider("trial", tmp_path / "private", limit=USD // 2, max_calls=3)
    return backend, record, secret


def test_model_stream(fake_service):
    backend, record, secret = fake_service
    record["response"] = httpx.Response(
        200,
        text=(
            'data: {"model":"mock","choices":[{"delta":{"content":"OK"},"finish_reason":"stop"}]}\n\n'
            'data: {"choices":[],"usage":{"prompt_tokens":100,"completion_tokens":3}}\n\n'
            "data: [DONE]\n\n"
        ),
    )
    query = {"model": provider.MODEL, "messages": [{"role": "user", "content": "test"}]}
    data = b"".join(backend.stream("engineer", query))
    assert data.count(b"[DONE]") == 1
    assert backend.ledger.totals() == {"calls": 1, "unsettled": 0, "ceiling_usd": 0.0000336}
    assert record["request"]["stream_options"]["include_usage"]
    for f in backend.root.glob("*/*"):
        raw = gzip.open(f).read() if f.suffix == ".gz" else f.read_bytes()
        assert secret.encode() not in raw


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="data: [DONE]\n\n"),
        httpx.Response(200, text='data: {"choices":[]}\n\n'),
        httpx.Response(429, json={"error": {"code": "too_many_requests"}}),
    ],
)
def test_unknown_usage_keeps_reservation(fake_service, response):
    backend, record, _ = fake_service
    record["response"] = response
    query = {"model": provider.MODEL, "messages": [{"role": "user", "content": "test"}]}
    with pytest.raises(RuntimeError):
        list(backend.stream("proxy", query))
    assert backend.ledger.totals()["ceiling_usd"] == RESERVE / USD
    assert backend.ledger.totals()["unsettled"] == 1
    with pytest.raises(Exhausted):
        list(backend.stream("engineer", query))
