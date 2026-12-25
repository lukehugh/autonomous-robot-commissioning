"""Shared host ledger. Store integer nanodollars so a cache hit is priced exactly."""

import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

USD = 1_000_000_000
PROJECT_LIMIT = 15 * USD
RUN_USD = 2.25
# DeepSeek Flash peak USD prices on 2026-12-25, in nanodollars per token.
# https://api-docs.deepseek.com/quick_start/pricing/
CACHE_HIT = 6
CACHE_MISS = 300
OUTPUT = 1_200
CONTEXT_CEILING = 1_100_000
OUTPUT_CEILING = 8192
EXTENDED_OUTPUT = 65536
LEDGER_PATH = Path.home() / ".local/state/arc/deepseek.sqlite3"


def reservation(output_limit):
    if type(output_limit) is not int or output_limit not in (OUTPUT_CEILING, EXTENDED_OUTPUT):
        raise ValueError("Unsupported output budget")
    return CACHE_MISS * CONTEXT_CEILING + OUTPUT * output_limit


RESERVE = reservation(OUTPUT_CEILING)


class Exhausted(Exception):
    pass


def upper_cost(usage: dict, output_limit=OUTPUT_CEILING) -> int:
    prompt = usage.get("prompt_tokens")
    output = usage.get("completion_tokens")
    if not (
        type(prompt) is int
        and type(output) is int
        and 0 < prompt <= CONTEXT_CEILING
        and 0 <= output <= output_limit
    ):
        raise ValueError("Usage outside reservation assumptions")
    hit = usage.get("prompt_cache_hit_tokens")
    miss = usage.get("prompt_cache_miss_tokens")
    if not (
        type(hit) is int and type(miss) is int and hit >= 0 and miss >= 0 and hit + miss == prompt
    ):
        hit = 0
        miss = prompt
    return hit * CACHE_HIT + miss * CACHE_MISS + output * OUTPUT


class Ledger:
    def __init__(
        self,
        path: Path = LEDGER_PATH,
        *,
        project_limit: int | None = PROJECT_LIMIT,
        output_limit=OUTPUT_CEILING,
    ):
        self.path = path
        self.project_limit = project_limit
        self.output_limit = output_limit
        self.reservation = reservation(output_limit)
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with self.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS calls_usd (
                id TEXT PRIMARY KEY, run TEXT NOT NULL, role TEXT NOT NULL, started_ns INTEGER NOT NULL,
                charge INTEGER NOT NULL, state TEXT NOT NULL, prompt INTEGER, output INTEGER)""")

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, timeout=20)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    @staticmethod
    def _total(db, run=None):
        # Include old reservations without modifying their records. The original
        # Flash tariff maps one micro-yuan to 150 nanodollars at every tier.
        rows = "SELECT run,charge,prompt FROM calls_usd"
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='calls'").fetchone():
            rows += " UNION ALL SELECT run,charge*150,prompt FROM calls"
        query = f"SELECT COALESCE(SUM(charge),0), COUNT(*), COUNT(*)-COUNT(prompt) FROM ({rows})"
        if run is None:
            return db.execute(query).fetchone()
        return db.execute(query + " WHERE run=?", (run,)).fetchone()

    def totals(self, run=None):
        with self.transaction() as db:
            amount, count, unsettled = self._total(db, run)
        return {"calls": count, "ceiling_usd": amount / USD, "unsettled": unsettled}

    def reserve(self, run: str, role: str, limit: int, max_calls: int):
        ticket = uuid.uuid4().hex
        with self.transaction() as db:
            amount, count, _ = self._total(db, run)
            if (
                self.project_limit is not None
                and self._total(db)[0] + self.reservation > self.project_limit
            ):
                raise Exhausted("Project limit")
            if amount + self.reservation > limit or count >= max_calls:
                raise Exhausted("Experiment limit")
            db.execute(
                "INSERT INTO calls_usd VALUES (?,?,?,?,?,'reserved',NULL,NULL)",
                (ticket, run, role, time.time_ns(), self.reservation),
            )
        return ticket

    def settle(self, ticket, usage):
        charge = upper_cost(usage, self.output_limit)
        with self.transaction() as db:
            cursor = db.execute(
                """UPDATE calls_usd SET charge=?,state='settled',prompt=?,output=?
                                 WHERE id=? AND state='reserved' AND charge=?""",
                (
                    charge,
                    usage["prompt_tokens"],
                    usage["completion_tokens"],
                    ticket,
                    self.reservation,
                ),
            )
            if cursor.rowcount != 1:
                raise ValueError("Unknown or already settled ticket")
        return charge


if __name__ == "__main__":
    print(Ledger().totals())
