"""The weekly spending cap.

Before every AI call the tracker works out the most that call could cost: the prompt's length at a
deliberately high tokens-per-character rate, plus the full output allowance, at the prices in
config.toml. It makes the call only if that worst case still fits under this week's cap. After the
call it records the actual cost from the API's own token counts. Spending is kept in data/spend.json,
so every run in the same week (Monday to Sunday, Eastern time) draws on the same $2.
"""
from __future__ import annotations

import datetime as dt

CHARS_PER_TOKEN_WORST_CASE = 2.5  # real text runs about 3.5 to 4 characters per token


class BudgetExceeded(Exception):
    pass


def week_key(day: dt.date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


class Budget:
    def __init__(self, config: dict, store, today: dt.date):
        b = config["budget"]
        self.limit = float(b["weekly_usd"])
        self.reserve = float(b.get("legislation_reserve_usd", 0))
        self.fallback = bool(b.get("fallback_to_triage_model", True))
        self.prices = b["prices"]
        for role in ("triage", "summary"):
            model = config["models"][role]
            if model not in self.prices:
                raise ValueError(f"config.toml has no price for model '{model}' under [budget.prices]")
        self.store = store
        self.week = week_key(today)
        self.ledger: dict = store.load("spend.json", {})
        self.ceiling = self.limit
        self.out_of_credit = False   # set when the Anthropic account runs dry mid-run

    @property
    def spent(self) -> float:
        return float(self.ledger.get(self.week, 0.0))

    def _price(self, model: str, input_tokens: float) -> tuple[float, float]:
        p = self.prices[model]
        if input_tokens > 100_000 and "input_over_100k" in p:
            return float(p["input_over_100k"]), float(p.get("output_over_100k", p["output"]))
        return float(p["input"]), float(p["output"])

    def worst_case(self, model: str, prompt_chars: int, max_tokens: int) -> float:
        tokens_in = prompt_chars / CHARS_PER_TOKEN_WORST_CASE + 50
        pin, pout = self._price(model, tokens_in)
        return (tokens_in * pin + max_tokens * pout) / 1_000_000

    def affordable(self, model: str, prompt_chars: int, max_tokens: int) -> bool:
        if self.out_of_credit:
            return False
        return model in self.prices and self.spent + self.worst_case(model, prompt_chars, max_tokens) <= self.ceiling

    def record(self, model: str, usage: dict) -> float:
        tokens_in = (usage.get("input_tokens") or 0) + (usage.get("cache_creation_input_tokens") or 0) \
            + (usage.get("cache_read_input_tokens") or 0)
        tokens_out = usage.get("output_tokens") or 0
        pin, pout = self._price(model, tokens_in)
        cost = (tokens_in * pin + tokens_out * pout) / 1_000_000
        self.ledger[self.week] = round(self.spent + cost, 6)
        # keep about six months of weekly totals
        self.ledger = dict(sorted(self.ledger.items())[-26:])
        self.store.save("spend.json", self.ledger)
        return cost

    def summary(self) -> dict:
        return {"week": self.week, "spent": round(self.spent, 4), "limit": self.limit}
