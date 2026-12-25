"""Cost actual work separately from proposals, using a frozen factory scenario."""

import math
from decimal import ROUND_HALF_UP, Decimal

DIMENSIONS = ("tech_min", "eng_min", "machine_min", "buy_usd", "down_min")


def amount(value):
    if type(value) not in (int, float) or not 0 <= value <= 1e7 or not math.isfinite(value):
        raise ValueError("Amounts must be non-negative finite numbers")
    return Decimal(str(value))


def money(value):
    return float(value.quantize(Decimal(".01"), rounding=ROUND_HALF_UP))


def price(factory, work):
    """Quantities are totals per step. The ranges are sensitivity cases, not probabilities."""
    if not isinstance(work, dict) or set(work) != {"steps", "lead_min"}:
        raise ValueError("Expected steps and lead_min")
    lead = amount(work["lead_min"])
    steps = work["steps"]
    if not isinstance(steps, list) or not 1 <= len(steps) <= 64:
        raise ValueError("Expected 1 to 64 steps")
    totals = dict.fromkeys(DIMENSIONS, Decimal(0))
    cost = low = high = Decimal(0)
    for step in steps:
        if not isinstance(step, dict) or step.keys() - set(DIMENSIONS) - {
            "work",
            "basis",
            "evidence",
        }:
            raise ValueError("Unsupported step field")
        for key in ("work", "basis"):
            v = step.get(key)
            if not isinstance(v, str) or not v.strip() or len(v) > 1200:
                raise ValueError("Each step needs work and basis")
        evidence = step.get("evidence")
        if not isinstance(evidence, str) or evidence not in factory["multipliers"]:
            raise ValueError("Use anchor, analogy or rough evidence")
        line = Decimal(0)
        for key in DIMENSIONS:
            qty = amount(step.get(key, 0))
            totals[key] += qty
            line += qty * amount(factory["rates_per_unit"][key])
        if line < Decimal(".01"):
            raise ValueError("List the actual resources used by each step")
        lo, hi = factory["multipliers"][evidence]
        low += line * amount(lo)
        cost += line
        high += line * amount(hi)
    if totals["down_min"] > lead:
        raise ValueError("Line outage cannot exceed lead time")
    return {
        "steps": steps,
        "lead_min": float(lead),
        **{k: float(v) for k, v in totals.items()},
        "low_usd": money(low),
        "cost_usd": money(cost),
        "high_usd": money(high),
    }


class ServiceBook:
    def __init__(self, factory, limit):
        self.factory = factory
        self.limit = amount(limit)
        self.records = []

    def prepare(self, bill, *, performed=False):
        if not isinstance(bill, dict) or bill.keys() - {"incurred", "quote"}:
            raise ValueError("Provide a bill with incurred and/or quote")
        priced = {key: price(self.factory, value) for key, value in bill.items()}
        if performed and "incurred" not in priced:
            raise ValueError("Work already performed requires an incurred bill")
        if self.spent + amount(priced.get("incurred", {}).get("cost_usd", 0)) > self.limit:
            raise ValueError(
                "Would exceed the available service budget. Revise the scope or quote."
            )
        return priced

    @property
    def spent(self):
        return sum(
            (amount(item["incurred"]["cost_usd"]) for item in self.records if "incurred" in item),
            Decimal(0),
        )

    def record(self, request, action, priced):
        self.records.append({"request": request, "action": action, **priced})

    def totals(self):
        incurred = [r["incurred"] for r in self.records if "incurred" in r]
        return {
            "factory": self.factory["revision"],
            "spent_usd": money(self.spent),
            "remaining_usd": money(self.limit - self.spent),
            **{
                k: round(sum(r[k] for r in incurred), 6)
                for k in (*DIMENSIONS, "low_usd", "high_usd", "lead_min")
            },
            "quotes": sum("quote" in r for r in self.records),
        }

    def snapshot(self):
        return {"totals": self.totals(), "entries": list(self.records)}
