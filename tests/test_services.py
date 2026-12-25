import json
from pathlib import Path

import pytest

from arc.runtime.services import ServiceBook, price

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "src/arc/runtime"
FACTORY = json.loads((BENCH / "factory.json").read_text())


def work(**items):
    return {
        "steps": [{"work": "Order", "basis": "Stocked item", "evidence": "anchor", **items}],
        "lead_min": 60,
    }


def test_service_tariff_and_uncertainty():
    assert FACTORY["currency"] == "USD"
    assert price(FACTORY, work(tech_min=5))["cost_usd"] == 1.13
    priced = price(FACTORY, work(tech_min=10, eng_min=20, machine_min=5, buy_usd=3, down_min=5))
    assert (priced["low_usd"], priced["cost_usd"], priced["high_usd"]) == (14.85, 16.50, 18.98)
    book = ServiceBook(FACTORY, 15)
    quote = book.prepare({"quote": work(buy_usd=200)})
    book.record(1, "reply", quote)
    assert book.totals()["quotes"] == 1 and book.totals()["spent_usd"] == 0
    with pytest.raises(ValueError, match="incurred"):
        book.prepare({"quote": work(buy_usd=80)}, performed=True)
    book.record(2, "onsite", book.prepare({"incurred": work(eng_min=20)}))
    with pytest.raises(ValueError, match="exceed"):
        book.prepare({"incurred": work(buy_usd=6.01)})
    assert book.totals()["remaining_usd"] == 6
    book.record(2, "reply", book.prepare({"incurred": work(buy_usd=6)}))
    assert book.totals()["spent_usd"] == 15


@pytest.mark.parametrize(
    "bad",
    [
        work(tech_min=-1),
        work(tech_min=True),
        work(tech_min=float("nan")),
        work(down_min=61),
        work(other=5),
        work(buy_cny=10),
        work(evidence="real", tech_min=1),
        work(tech_min=2, basis=""),
        work(),
        {"lead_min": 5, "steps": []},
        {"lead_min": 1, "steps": None},
        {},
    ],
)
def test_reject_bad_service_quantities(bad):
    with pytest.raises(ValueError):
        price(FACTORY, bad)
