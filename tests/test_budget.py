import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from arc.runtime.budget import PROJECT_LIMIT, RESERVE, USD, Exhausted, Ledger, upper_cost
from arc.runtime.provider import MODEL, prepare


def test_shared_cap_under_concurrency(tmp_path):
    path = tmp_path / "ledger.db"
    ledgers = [Ledger(path), Ledger(path)]

    def request(i):
        role = "engineer" if i % 2 else "proxy"
        try:
            return ledgers[i % 2].reserve(f"trial{i % 4}", role, PROJECT_LIMIT, 1000)
        except Exhausted:
            return None

    with ThreadPoolExecutor(10) as pool:
        tickets = [t for t in pool.map(request, range(60)) if t]
    assert len(tickets) == PROJECT_LIMIT // RESERVE
    assert Ledger(path).totals()["ceiling_usd"] <= PROJECT_LIMIT / USD
    assert Ledger(path).totals()["unsettled"] == len(tickets)


def test_budget_reconciliation(tmp_path):
    ledger = Ledger(tmp_path / "ledger.db")
    ticket = ledger.reserve("run", "engineer", USD // 2, 4)
    with pytest.raises(Exhausted):
        ledger.reserve("run", "proxy", USD // 2, 4)
    usage = dict(
        prompt_tokens=1100,
        completion_tokens=12,
        prompt_cache_hit_tokens=1000,
        prompt_cache_miss_tokens=100,
    )
    with pytest.raises(ValueError):
        ledger.settle(ticket, {})
    assert ledger.totals()["unsettled"] == 1
    assert ledger.settle(ticket, usage) == 50_400
    assert upper_cost({**usage, "prompt_cache_hit_tokens": 10000}) == 344_400
    with pytest.raises(ValueError):
        ledger.settle(ticket, usage)
    ledger.reserve("run", "proxy", USD // 2, 4)
    assert ledger.totals("run")["calls"] == 2
    with pytest.raises(Exhausted):
        ledger.reserve("run", "engineer", 15 * USD, 2)


def test_session_authorization_is_not_sticky(tmp_path):
    path = tmp_path / "ledger.db"
    session = Ledger(path, project_limit=None)
    for i in range(46):
        session.reserve(str(i), "engineer", USD // 2, 1)
    assert session.totals()["ceiling_usd"] > PROJECT_LIMIT / USD
    with pytest.raises(Exhausted, match="Experiment"):
        session.reserve("1", "proxy", USD // 2, 1)
    with pytest.raises(Exhausted, match="Project"):
        Ledger(path).reserve("another", "engineer", USD // 2, 1)


def test_legacy_tickets_retain_their_value_and_remain_read_only(tmp_path):
    path = tmp_path / "ledger.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE calls (run TEXT,charge INTEGER,prompt INTEGER)")
        db.execute("INSERT INTO calls VALUES ('old',2724288,NULL),('old',100000,1000)")
    ledger = Ledger(path, project_limit=USD // 2)
    old = {"ceiling_usd": 0.4236432, "calls": 2, "unsettled": 1}
    assert ledger.totals() == ledger.totals("old") == old
    with pytest.raises(Exhausted, match="Project"):
        ledger.reserve("new", "engineer", USD, 1)
    current = Ledger(path, project_limit=None)
    ticket = current.reserve("new", "engineer", USD, 1)
    assert (
        current.settle(
            ticket,
            {
                "prompt_tokens": 1,
                "completion_tokens": 0,
                "prompt_cache_hit_tokens": 1,
                "prompt_cache_miss_tokens": 0,
            },
        )
        == 6
    )
    assert current.totals("new")["ceiling_usd"] == 0.000000006
    assert current.totals()["ceiling_usd"] == 0.423643206
    assert current.totals("old") == old
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT SUM(charge) FROM calls").fetchone() == (2824288,)


def test_restrict_requests():
    good = {"model": MODEL, "messages": [{"role": "user", "content": "hello"}]}
    out = prepare(
        {**good, "max_tokens": 500000, "n": 100, "base_url": "anywhere", "headers": {"X": 1}}
    )
    assert out["max_tokens"] == 8192 and out["stream"]
    assert not {"headers", "base_url", "n"} & out.keys()
    with pytest.raises(ValueError):
        prepare({**good, "model": "expensive"})
    with pytest.raises(ValueError):
        prepare({**good, "tools": [{"type": "web_search"}]})
    with pytest.raises(ValueError):
        prepare(
            {
                **good,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image_url",
                                "image_url": {"url": "https://example.org/test.png"},
                            }
                        ],
                    }
                ],
            }
        )


def test_mixed_token_reservations_are_bound_to_ticket(tmp_path):
    from arc.runtime.budget import EXTENDED_OUTPUT, reservation

    path = tmp_path / "ledger.db"
    old = Ledger(path)
    new = Ledger(path, output_limit=EXTENDED_OUTPUT)
    assert new.reservation == 408_643_200
    ticket = new.reserve("large", "engineering", USD // 2, 5)
    with pytest.raises(ValueError):
        old.settle(ticket, {"prompt_tokens": 1, "completion_tokens": 1})
    assert old.totals()["unsettled"] == 1
    assert new.settle(ticket, {"prompt_tokens": 800, "completion_tokens": 50000}) == 60_240_000
    with pytest.raises(ValueError):
        reservation(1_000_000)
    submitted = prepare(
        {"model": MODEL, "messages": [{"role": "user", "content": "test"}], "max_tokens": 8},
        output_limit=EXTENDED_OUTPUT,
    )
    assert submitted["max_tokens"] == 65536
